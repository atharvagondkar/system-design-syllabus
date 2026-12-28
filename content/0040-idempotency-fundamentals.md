---
title: Idempotency fundamentals
group: 2 · Fundamentals
order: 40
---

# Idempotency fundamentals

## Definition

Idempotency is the property that performing an operation multiple times has the same effect as performing it once. An idempotent API accepts a client-supplied idempotency key (or derives one from natural business identity) so that retries — from timeouts, double clicks, queue redelivery, or a load balancer replay — return the original outcome instead of creating a second charge, order, or reservation. It is the standard answer to the fact that networks cannot distinguish 'request never arrived' from 'response was lost'.

## Intuition

A lift button is the everyday version: pressing it five times still summons one lift, because the system records that the request is already registered. Without that memory, every retry is a new intention. The engineering content is entirely in the memory: where the key is stored, how long, what outcome is replayed, and what happens when two copies arrive simultaneously or the first attempt is still in flight.

## Diagram

```text
Client --POST /charge, Idempotency-Key: k--> API
   retry (same k) --------------------------> API
                                                  |
                                      Key store: k -> result
                                      first: execute + store
                                      replay: return stored result
                                      same k, diff payload: reject
```

## How it works / Formal theory

The usual protocol: the client generates a UUID per logical operation and sends it as an Idempotency-Key header, reusing it across retries of that operation only. The server atomically claims the key — typically an INSERT into a table with a unique constraint on (key, account/endpoint) storing a hash of the request payload, a status of in-progress/completed, and eventually the response status and body. A duplicate with the same payload hash returns the stored response; the same key with a different payload is a client bug and should return 422/409 rather than silently replaying. If the first attempt is still running, the duplicate either waits briefly, returns 409 with retry guidance, or returns the in-progress state, depending on how long operations take.

Storage and retention are capacity decisions. Keys must live at least as long as any retry can plausibly arrive: payment APIs commonly retain 24 hours; queue consumers may need days. At a hypothetical 5,000 writes/s with 24-hour retention that is 432 million rows before expiry — too many for a naive table — so real designs use TTL expiry, partition by day, store keys in a fast KV store with TTL, or scope idempotency to the operations that need it (money movement, order creation) rather than every POST. The claim must be atomic with, or before, the side effect: claiming after charging leaves a crash window where the charge happened but no record exists, and the retry charges again.

Natural idempotency is preferable where the domain allows it: PUT to a client-chosen resource ID, 'set status to X' rather than 'advance status', deduplication on a unique business constraint such as (order_id, payment_attempt). Where operations are inherently incremental — add funds, append a ledger entry — the key table is unavoidable, and downstream systems need their own keys propagated so the whole chain, not just the edge, is retry-safe.

```text
claim: INSERT key (unique) -> winner executes, losers replay stored response
rows_retained = write_rate_per_sec x retention_seconds
same key + different payload hash -> 422 (client bug), never replay
```

```text
Client ──POST /charges  Idempotency-Key: k1──▶ API ──▶ claim k1 ──▶ charge ──▶ store response
Client ──retry same k1 (timeout)────────────▶ API ──▶ k1 exists ──▶ return stored response
```

## Worked example

Hypothetical: a payments API handles 800 charge attempts/s. Mobile clients retry on timeout; measurement shows 2.3% of logical charges are submitted at least twice, which without protection would double-charge about 18 customers per second at peak. With 24-hour key retention the key store holds 800 × 86,400 ≈ 69 million live keys; at roughly 200 bytes per record including index overhead that is about 14 GB, comfortably held in a partitioned Postgres table with daily partitions dropped after expiry, or a Redis cluster with TTLs if lookup latency must stay under a millisecond. The response body stored for replay is capped — store the charge ID and re-serialise rather than caching large payloads.

## Comparisons & trade-offs

| Approach | Mechanism | Strength | Weakness |
|---|---|---|---|
| Idempotency key | Client UUID + server claim table | Works for any POST | Storage, retention, in-flight handling |
| Natural key | Unique business constraint | No extra protocol | Only where domain has identity |
| PUT / set-state | Client-chosen ID, replace semantics | Simple, cache-friendly | Not for incremental operations |
| Dedupe window | Hash of payload within minutes | No client change | False positives on legit repeats |

## Failure modes & traps

- Generating a fresh key per retry attempt defeats the entire mechanism; the key identifies the logical operation, not the HTTP request.
- Claiming the key after performing the side effect leaves a crash window that double-executes on retry; claim first, then execute, then record outcome.
- Returning a generic error for in-flight duplicates invites clients to retry with a new key; return a clear 409/in-progress signal instead.
- Forgetting payload-hash comparison means a reused key silently replays an unrelated response and masks client bugs.
- Expiring keys sooner than the slowest retry path (queue redelivery after a weekend outage) reopens the duplicate window.

## Interview follow-ups

**Q: Why not rely on exactly-once delivery instead?**

End-to-end exactly-once across independent systems is not achievable in general; what exists is at-least-once delivery plus idempotent processing, which yields effectively-once outcomes. Idempotency is how you build that.

**Q: What should a duplicate request receive while the original is in flight?**

Either wait a bounded time for completion, or 409 with a Retry-After hint. What it must not receive is permission to execute a second copy, and the client must be told to reuse the same key.

**Q: How long do you retain keys?**

Longer than the maximum plausible retry horizon: client retry budgets, queue redelivery, and manual replays after incidents. 24 hours is a common floor for payments; align it with your DLQ replay policy.

**Q: Where does the key store live at high write rates?**

A partitioned relational table with TTL/drop of old partitions, or a KV store with native TTL. Size it with write rate × retention × record size, and keep the claim operation a single atomic insert.

**Q: Does GET/PUT/DELETE need keys?**

Safe and naturally idempotent methods do not, provided implementations honour the semantics — a DELETE that errors on second call is fine, one that deletes the next item is not. Keys are for POST-style creation and incremental operations.

## Deep dive — derivations, edge cases and decision rules

Idempotency exists because a timeout leaves the client in an undecidable state: the request may never have arrived, may have executed with the response lost, or may still be executing. Retrying is necessary for reliability yet unsafe for non-idempotent effects, so the server must remember outcomes keyed by a client-generated key. Formally, for operation $f$ and key $k$, the store maintains a mapping $k\mapsto(\text{request hash},\text{status},\text{response})$ with transitions absent $\rightarrow$ in-progress $\rightarrow$ completed, guarded by an atomic insert so concurrent duplicates cannot both execute: exactly one wins the insert, others observe in-progress and either wait, return a conflict, or poll. Storage cost scales as

$$S = \lambda_{\text{keyed}} \times T_{\text{retention}} \times s_{\text{record}}, \qquad P_{\text{collision}}\approx\frac{n^{2}}{2\cdot2^{b}}$$

for $n$ keys of $b$ bits; with 128-bit random keys collision risk is negligible, whereas sequential or timestamp-derived keys collide across clients and must be scoped per account. Retention must exceed the maximum retry horizon — client retry policy plus queue redelivery plus human replay — because an expired key silently converts a late retry into a fresh execution. The request hash matters equally: reusing a key with a different payload must be rejected, not replayed, or a buggy client receives a success response for an operation never performed.

**Second worked example (hypothetical).** A payments API processes 2,000 charges/s, each keyed, with records of 400 B retained 72 hours. Key-store size is $2{,}000\times259{,}200\times400\text{ B}\approx207$ GB before replication — large enough to demand TTL expiry, compact records storing response references rather than full bodies, and partitioning by key hash. Sensitivity: cutting retention to 24 hours shrinks storage to about 69 GB but breaks a client that retries after a weekend outage; storing only status and charge ID (120 B) at 72 hours needs about 62 GB and reconstructs the response from the charge record, the better trade. If duplicate rate during an incident reaches 30%, the store absorbs 2,600 lookups/s while executions stay at 2,000/s, so lookup capacity, not execution capacity, must be provisioned for retry storms.

Edge cases: the first attempt crashes after charging but before recording completion, leaving in-progress forever unless the charge and key record commit in one transaction or a reconciliation job resolves stale in-progress entries against the downstream system; two duplicates arriving simultaneously race unless insertion is atomic; keys generated per retry attempt instead of per logical operation defeat the mechanism entirely; idempotency at the API layer does not protect downstream calls unless the key, or a derived one, propagates to each side effect; and naturally idempotent operations (PUT to a fixed resource, setting a value) still need version checks to avoid lost updates masquerading as safe retries. HTTP semantics help only partly: PUT and DELETE are defined idempotent, POST is not, which is precisely where keys are required.

Decision rules: require client-generated UUID keys on every non-idempotent POST with side effects, scope keys per account, store request hash plus outcome atomically with the effect where possible, define in-progress behaviour explicitly, retain keys beyond the longest credible retry window, propagate derived keys downstream, and test duplicate, concurrent and crash-mid-operation cases. Measure duplicate rate as a signal of client or network distress.

Client guidance completes the contract: document that keys must be generated once per logical operation and reused across retries, how long they are retained, and what error a payload mismatch returns. Server metrics should track key reuse rate, in-progress conflicts and stale in-progress age, since each signals a distinct failure class. For queue consumers, derive the idempotency key from the message identity rather than generating a fresh one per delivery, and store processed markers transactionally with the consumer's own state change wherever the datastore allows.

### Sources

- Stripe idempotent requests documentation: https://docs.stripe.com/api/idempotent_requests
- HTTP semantics, RFC 9110: https://www.rfc-editor.org/rfc/rfc9110

## Cheat sheet

- Retry ambiguity (lost request vs lost response) is why idempotency exists.
- Protocol: client UUID per logical operation, atomic server claim, stored response replay.
- Same key + different payload = 422; in-flight duplicate = wait or 409, never re-execute.
- Size the store: rate × retention × record size; partition and expire aggressively.
- Propagate keys downstream so the whole chain is retry-safe, not just the edge.

---
title: Idempotent API design end to end
group: 13 · Architecture patterns
order: 260
---
# Idempotent API design end to end

## Definition
Idempotent API design ensures that repeating a request has the same effect as making it once, so clients can safely retry after timeouts and network failures without double-charging, double-booking, or duplicating resources. HTTP methods GET/PUT/DELETE are idempotent by specification; POST is not, so creation/payment endpoints accept an idempotency key — a client-generated unique ID per logical operation — which the server records with the operation's result, returning the stored result for retries with the same key. End-to-end idempotency extends the property through queues, consumers, and downstream calls, because a retry can duplicate at every hop.

## Intuition
Networks fail ambiguously: a timeout means 'unknown', not 'failed'. Without idempotency, the client's only choices are retry-and-risk-duplication or not-retry-and-risk-loss. Idempotency keys dissolve the dilemma: retry freely, the server deduplicates. Every payment, booking, and order system that has ever double-charged a customer learned this the expensive way.

## Diagram

```
[Client: Idempotency-Key] --> [API] --> [Store key + response]
        retry with same key -> replay stored response, no double effect
```

## How it works / Formal theory
**Mechanism.** Client generates a UUID per logical operation (not per attempt) and sends `Idempotency-Key: <uuid>` on POST. Server, atomically with executing the operation, stores key + request fingerprint (hash of parameters) + response/status, scoped to the authenticated account. Retry with same key and same fingerprint returns stored response without re-executing. Same key, different fingerprint is a client bug: reject (409/422). Concurrent duplicates: one executes, others wait or receive 409 with retry guidance — implemented via unique constraint on (account, key) and transactional insert-first patterns. Keys expire after a window (24 hours is a common choice, Stripe-style) balancing storage against retry horizons; document it.

**Storage design.** Idempotency record in the same database/transaction as the business operation where possible; otherwise a dedicated store with atomic claim semantics (insert-if-absent). Store response body/status for replay, or resource ID to reconstruct it. Record state machine: in-progress → completed/failed; a crashed in-progress record needs lease/timeout recovery so retries are not blocked forever.

**End-to-end.** The API key dedupes the edge; internal hops need their own: message consumers dedupe by event/message ID in an inbox table within the processing transaction; downstream API calls propagate derived idempotency keys (order ID as key to payment provider) so a retried workflow does not double-charge at the provider; database writes use upserts/natural keys and unique constraints as the last line of defence. Naturally idempotent designs help: PUT with client-chosen resource IDs, state-machine transitions guarded by current state (`UPDATE ... WHERE status='pending'`), and conditional requests (ETag/If-Match) for update conflicts.

**Semantics details.** Idempotency is about effect, not identical responses — but replaying the original response (including generated IDs) is what clients need. Error responses: store and replay deterministic failures (validation), but allow retry after transient failures — define which outcomes are recorded. Keys must be unguessable/scoped per account to prevent cross-tenant replay probing.

## Worked example
Hypothetical: checkout POST /payments with idempotency key. Client times out at 3 s; server actually completed the charge at 3.2 s. Client retries with same key: server finds completed record, returns original 201 with same payment ID — one charge. Volume maths: 2 million payments/day, key record ~500 bytes with stored response → 1 GB/day, 24-hour retention with index on (account, key) is trivial storage; the cost is engineering correctness, not capacity. Failure drill: two concurrent retries race — unique constraint lets one claim execution, the other waits 500 ms and replays, or returns 409 instructing retry. Downstream: payment provider call uses order ID as its idempotency key, so even if the API layer executed twice, the provider dedupes. Reconciliation job nightly compares orders, payments, and provider records for duplicates the layers missed.

## Comparisons & trade-offs
| Layer | Mechanism | Duplication prevented |
|---|---|---|
| API edge | Idempotency-Key + stored response | Client retry double-submit |
| Database | Unique constraints, upserts, state guards | Concurrent execution races |
| Queue consumer | Inbox/dedupe table in processing txn | Redelivery reprocessing |
| Downstream call | Propagated/derived key (order ID) | Provider double-charge |
| Workflow/saga | Step records, compensations | Partial retry re-execution |
| Reconciliation | Nightly cross-system comparison | Whatever slipped through |

## Failure modes & traps
- **Key per attempt instead of per logical operation** — retries get fresh keys and dedupe never triggers.
- **Storing the key without atomicity** (check-then-execute race) letting concurrent duplicates both run.
- **No request fingerprint check**, so key reuse with different parameters silently returns the wrong operation's result.
- **Idempotency only at the edge** while consumers/downstream calls duplicate internally.
- **Recording transient failures permanently**, blocking legitimate retries after a 503.
- **In-progress records with no lease**, wedging retries forever after a crash.
- **Keys not scoped to account**, enabling cross-tenant probing/replay.

## Interview follow-ups
**Q: How long should keys be retained?** A: Long enough to cover client retry horizons — 24 hours is a common documented choice; longer for financial operations with offline retries. Retention is a contract, publish it.

**Q: Concurrent duplicate requests?** A: Atomic claim via unique constraint: one executes, others wait briefly or get 409 with retry guidance, then replay the stored result. Never execute both.

**Q: Same key, different parameters?** A: Reject as client error (409/422) using a stored request fingerprint. Silently replaying the first result for a different operation is a correctness and security bug.

**Q: PUT versus POST with key for creation?** A: Client-chosen IDs with PUT give natural idempotency when clients can mint IDs. Server-generated IDs need POST + idempotency key. Both are valid; choose by ID ownership.

**Q: How does this interact with exactly-once messaging?** A: Brokers deliver at-least-once; idempotent consumers (inbox dedupe in the processing transaction) create effectively-once processing. Idempotency is the mechanism, exactly-once the emergent property.

## Deep dive — derivations, edge cases and decision rules

**Collision, retention, and claim contention.** Idempotency keys must be unique per logical operation within their scope and retention window. With random $b$-bit keys and $n$ operations in the window, birthday collision probability is approximately $n^2/2^{b+1}$; for UUIDv4 ($b=122$ random bits) and even $n=10^9$ operations, this is negligible, whereas short sequential or timestamp-derived keys collide by construction when clients share clocks. Retention storage is $n \times s$ for record size $s$, but the binding constraint is usually index write rate: every operation pays one extra indexed insert, so at $R$ operations per second the idempotency store must sustain $R$ writes plus replay reads, placing it on the critical path of the operation it protects. Concurrent duplicate handling is a claim race: if duplicates arrive within the execution window $w$ at rate $\lambda_d$, expected contenders per operation are $\lambda_d w$, and the design must decide whether contenders wait, fail fast with retry guidance, or poll for the result. Waiting ties up connections; failing fast pushes complexity to clients; the right choice depends on $w$ relative to client timeout.

$$P(\text{collision})\approx\frac{n^2}{2^{b+1}} \qquad \text{storage}=n\cdot s$$

Fingerprinting closes the misuse hole: storing a hash of canonicalised parameters lets the server distinguish a genuine retry from key reuse with different intent, at the cost of defining canonicalisation precisely.

**Second example (hypothetical).** A food-delivery platform processes 600,000 orders per day, each with an idempotency record of about 400 bytes retained for 48 hours, giving roughly 480 MB of records plus index overhead, which is trivial. The harder number is peak rate: lunch peak reaches 90 orders per second, and client retries during a payment-provider slowdown add 30% duplicate attempts, so the claim path must handle about 117 claims per second with atomic insert semantics. Sensitivity check: if retention doubles to 96 hours, storage doubles to about 960 MB but claim rate is unchanged, showing retention is a storage decision while atomicity is a throughput decision; if peak orders double to 180 per second, claim writes double and a single-writer idempotency table may become the bottleneck, favouring partitioning by account. If execution window $w$ grows from 1 second to 10 seconds during provider slowness, concurrent contenders grow tenfold, so wait-based duplicate handling would exhaust connection pools exactly during incidents.

**Edge cases beyond the usual list.** A client that regenerates its key after an app restart mid-operation defeats deduplication unless the key is persisted with the draft order. Idempotency records stored in a cache with eviction can vanish before the retention promise, silently re-enabling duplicates. Replaying a stored response containing a now-expired signed URL or token breaks the retrying client. Partial failures where the charge succeeded but the response record failed to persist require reconciliation, not just replay. Keys scoped globally rather than per account let one tenant probe another's operations. A downstream provider with a shorter key-retention window than your own reopens duplication at that hop after its window expires. Deterministic error replay can trap clients whose request failed validation for a transient reason, such as a temporarily frozen account.

**Decision rules.** If clients can mint stable resource IDs, then prefer PUT-style natural idempotency because it removes the separate key store. If execution windows can stretch during incidents, then fail concurrent duplicates fast with retry guidance because waiting contenders exhaust pools. If the operation moves money, then retain keys beyond the longest plausible client retry horizon because storage is cheap relative to double charges. If a hop cannot store its claim atomically with its effect, then add reconciliation because the gap will eventually produce duplicates. If fingerprints differ for the same key, then reject loudly because silent replay masks client bugs and possible abuse. If downstream retention is shorter than yours, then align windows or add your own guard because end-to-end idempotency is only as strong as the weakest hop.

### Sources
- [RFC 9110: HTTP Semantics](https://www.rfc-editor.org/rfc/rfc9110.html)
- [Stripe API: Idempotent requests](https://docs.stripe.com/api/idempotent_requests?lang=python)

## Cheat sheet
- Client UUID per logical operation; server stores key+fingerprint+response scoped to account, replays on retry.
- Atomic claim (unique constraint) for concurrent duplicates; fingerprint mismatch = reject.
- Retention documented (24h common); transient failures retryable, deterministic outcomes replayed.
- End-to-end: inbox dedupe for consumers, derived keys downstream, unique constraints/upserts in DB.
- State-guarded transitions and client-chosen IDs make operations naturally idempotent.

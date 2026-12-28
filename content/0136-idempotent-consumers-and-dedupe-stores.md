---
title: Idempotent consumers and dedupe stores
group: 6 · Distributed systems theory
order: 136
---
# Idempotent consumers and dedupe stores

> 6.2 Consensus & coordination · Priority P0

## Definition

An idempotent consumer processes the same message multiple times with the same observable effect as processing it once. Because at-least-once delivery guarantees duplicates — retries, redeliveries after crashes, rebalancing — idempotency is the consumer-side obligation that turns at-least-once delivery into effectively-once processing. Implementations: a dedupe store recording processed message IDs transactionally with effects (inbox pattern), naturally idempotent operations (upserts keyed by deterministic IDs, setting absolute values), or version checks that reject stale/duplicate updates.

## Intuition

Duplicates are not an edge case; they are the delivery contract. A consumer that crashes after applying an effect but before acknowledging will see the message again. Designing for that replay from the start — asking "what happens if this runs twice, or ten times, possibly concurrently?" — is cheaper than auditing double-charges later. The strongest designs make the operation itself idempotent so no separate dedupe bookkeeping can drift from the effect.

## Diagram

```text
Message (id=m) --> Consumer --txn: [insert inbox m + apply effect]--> DB
Redelivery of m: inbox insert conflicts -> skip effect, ack
Natural idempotency: INSERT ON CONFLICT DO NOTHING, SET status='paid'
Dedupe store retention must exceed redelivery window.
```

## How it works / Formal theory

Patterns in descending robustness: (1) natural idempotency — `INSERT ... ON CONFLICT DO NOTHING` with deterministic keys, `SET status='paid'` rather than increment; (2) inbox/dedupe table — message ID primary key inserted in the same transaction as effects, conflict means duplicate; (3) version/sequence checks — apply update only if its version exceeds the stored version (optimistic concurrency); (4) dedupe cache (Redis SET NX with TTL) — fast but the cache write and effect are not atomic, so a crash between them reopens duplicates.

```
Consumer transaction:
  BEGIN;
    INSERT INTO inbox(message_id) VALUES (?)   -- duplicate -> unique violation -> skip
    ... apply business effects ...
  COMMIT;  -- then ack/offset-commit; crash before ack -> redelivery -> dedupe hit
Dedupe retention > max redelivery horizon (broker retention + replay policy)
Concurrent duplicates: unique constraint serialises; loser must handle violation gracefully
```

Message IDs must be stable across redelivery (producer-assigned event ID, not broker offset alone if replays regenerate), and scoped appropriately (per aggregate or global UUID).

## Worked example (hypothetical)

Hypothetical: an inventory consumer decrements stock per OrderPlaced event, 3,000 events/sec. Without idempotency, a deploy causing 1% redelivery double-decrements ~30 orders/sec, corrupting stock within minutes. With an inbox table: each event ID inserts in the same transaction as the decrement; duplicates hit the unique constraint and skip. Cost: one extra indexed insert per event, and inbox growth of 3,000 rows/sec ≈ 260M rows/day, so prune IDs older than 7 days (broker retention) in batches, keeping ~1.8B rows worst-case — too many; instead partition inbox by day and drop old partitions, or store dedupe as a unique column on the orders table itself where the business record already lives. Natural-idempotency alternative: record `stock_reservations(order_id PRIMARY KEY, qty)` and compute availability from reservations, making the reservation insert itself the dedupe.

## Comparisons & trade-offs

| Technique | Atomic with effect? | Extra storage | Weakness |
| --- | --- | --- | --- |
| Natural idempotency (upsert/absolute set) | Yes, inherent | None | Not all operations can be shaped this way |
| Inbox/dedupe table | Yes, same transaction | One row per message | Growth; pruning discipline |
| Version check | Yes | Version column | Needs ordered versions per aggregate |
| Redis dedupe cache | No | TTL'd keys | Crash window reopens duplicates |
| Broker exactly-once | Within broker only | Broker state | External effects unprotected |

## Failure modes & traps

- Dedupe check and effect in separate transactions/systems, reopening the crash window.
- Message IDs regenerated on producer retry, so duplicates look like new messages.
- Dedupe retention shorter than replay/redelivery horizon, including manual replays.
- Concurrent duplicate delivery racing past a check-then-act dedupe without a unique constraint.
- Side effects outside the transaction (email, API call) fired before dedupe commits.

## Interview follow-ups

**Q: Where should dedupe live?** A: In the same transaction as the effects — inbox table or unique constraint on the business record.

**Q: How long retain dedupe IDs?** A: Beyond the maximum possible redelivery: broker retention, consumer downtime, and manual replay policy, whichever is longest.

**Q: Idempotent vs deduped — difference?** A: Idempotent operations are inherently repeat-safe; dedupe records IDs to skip repeats of non-idempotent operations.

**Q: Handle concurrent duplicates?** A: Unique constraint as arbiter; the loser catches the violation and treats it as already-processed.

**Q: External API side effect?** A: Pass an idempotency key to that API; local dedupe alone cannot cover effects outside your transaction.

Testing idempotency should be routine: replay production-shaped message streams twice, shuffle duplicates concurrently, and assert final state equals single-delivery state. Chaos exercises that kill consumers between effect and acknowledgement specifically hunt the dedupe window. Metrics matter too — duplicate rate, dedupe-hit rate and redelivery lag tell operators whether duplicates are a trickle from deploys or a flood from a misconfigured visibility timeout. A sudden dedupe-hit spike often signals an upstream retry storm or a consumer group rebalance loop, making idempotency telemetry double as pipeline health monitoring. Finally, document for each consumer which pattern it uses and its dedupe retention, so replay decisions during incidents are informed rather than guessed.

Dedupe design should also specify behaviour when the dedupe store is unavailable: fail closed (pause consumption) for correctness-critical consumers, or fail open with alerting where duplicates are tolerable. Deciding during an incident invites the wrong default.

## Deep dive — derivations, edge cases and decision rules

Idempotency is a property of the state transition, not of the transport. A consumer applying effect $f$ for message $m$ is safe under redelivery when $f \circ f = f$ on reachable states, or when a dedupe record makes the second application a no-op. The dedupe-store version is a test-and-set that must be atomic with the effect: the unique constraint on message ID is the arbiter, and the transaction boundary is what converts "check then act" — racy under concurrent duplicates — into a serialisable decision. Two concurrent deliveries of the same message both attempt the insert; exactly one commits, the other receives a uniqueness violation and must treat it as success-already-done, not as an error to retry forever.

Sizing follows from retention. With arrival rate $\lambda$, retention window $R$, and per-key storage $s$ bytes including index overhead, dedupe storage is

$$S = \lambda R s$$

and insert load adds $\lambda$ indexed writes/sec to the database. This linear growth is the pattern's main cost, and it motivates the hierarchy: natural idempotency (deterministic keys, absolute-value sets, version-guarded updates) costs no extra storage; inbox tables cost $S$; cache-based dedupe costs less durability and is not atomic with the effect, so its crash window must be priced in.

**Second worked example (hypothetical).** A subscription-billing consumer receives invoice-paid webhooks at $800$/sec average, $3{,}000$/sec at month-end peaks. Providers retry for up to $3$ days, and the team wants a $14$-day dedupe window to cover manual replays. At average rate, $S = 800 \times 14 \times 86{,}400 \approx 9.7 \times 10^8$ keys; at roughly $80$ bytes per key with index, about $78$ GB — possible but wasteful, and pruning that table competes with billing writes. The better design anchors dedupe in the business record: the invoice row has a unique constraint on provider event ID for the payment that settled it, so a duplicate webhook finds the invoice already paid by that event and returns the original result. Sensitivity: if a provider incident replays a full day of webhooks ($69$ million) in an hour, duplicate lookups hit the invoice index at about $19{,}000$/sec; reads must be cheap and the duplicate path must not take row locks that block genuine payments, or the replay becomes a self-inflicted denial of service. A Bloom-filter pre-check could absorb most duplicate lookups, but its false positives would wrongly skip genuine first deliveries unless the filter only ever answers "definitely new" versus "check the database" — the safe direction for filtering duplicates.

Edge cases: message IDs that change across producer retries defeat dedupe entirely, so ID stability is a contract to test, not assume. Version-check idempotency fails when versions are assigned by skewed clocks rather than a per-aggregate sequence. Side effects outside the transaction — sending a receipt email inside the handler before commit — fire on every redelivery unless deferred via outbox. Dedupe stores that fail open during their own outage convert an infrastructure incident into double effects; fail-closed pausing is correct for money-moving consumers. Partial effects, where the handler updates two aggregates in separate transactions, leave windows where dedupe says done but half the effect is missing.

Decision rules: prefer natural idempotency whenever the operation can be reshaped; use an inbox table when it cannot, with retention exceeding broker retention plus replay policy, partitioned by time so pruning is a partition drop. Compute $\lambda R s$ before launch and revisit when $\lambda$ doubles. Make the duplicate path return the original outcome, keep it lock-light, and monitor dedupe-hit rate: a jump from $0.1\%$ to $5\%$ signals an upstream retry storm or rebalance loop, not a consumer bug. Test by replaying a production-shaped stream twice, concurrently, and diffing final state.

### Sources

- [PostgreSQL INSERT and ON CONFLICT documentation](https://www.postgresql.org/docs/current/sql-insert.html)
- [Redis documentation](https://redis.io/docs/)## Cheat sheet

- At-least-once delivery ⇒ duplicates are normal; consumers must be idempotent.
- Best: naturally idempotent writes; next: inbox table in the effect transaction.
- Stable message IDs, unique constraint arbiter, retention beyond redelivery horizon.
- Cache-based dedupe is not atomic with effects.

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

## Cheat sheet

- At-least-once delivery ⇒ duplicates are normal; consumers must be idempotent.
- Best: naturally idempotent writes; next: inbox table in the effect transaction.
- Stable message IDs, unique constraint arbiter, retention beyond redelivery horizon.
- Cache-based dedupe is not atomic with effects.

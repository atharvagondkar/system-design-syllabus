---
title: Event sourcing: event store, projections, snapshots
group: 7 · Async & streaming
order: 158
---
# Event sourcing: event store, projections, snapshots

## Definition
Event sourcing stores state changes as an append-only sequence of immutable domain events (`OrderPlaced`, `PaymentCaptured`, `OrderShipped`) rather than overwriting current state. Current state is derived by replaying an aggregate's events in order. An event store persists streams per aggregate with optimistic-concurrency appends; projections consume the global event log to build read models; snapshots periodically save derived state so replay does not start from event zero.

## Intuition
A bank statement is event-sourced: the balance is a fold over deposits and withdrawals, and the history explains every number. Overwriting a balance column destroys the explanation. Event sourcing keeps the explanation as the primary record and treats every current-state view — including the one the write side uses — as a derived, rebuildable cache of that history.

## Diagram

```text
Commands --> Aggregate --append events--> Event store (source of truth)
                          |
                          +--> Projection A: read table (queries)
                          +--> Projection B: search index
                          +--> Snapshot: rebuild fast without full replay
State = fold(events). Schema evolution via upcasters, forever.
```

## How it works / Formal theory
Each aggregate stream has a version; appends specify the expected version, so two concurrent writers cannot both succeed on the same version:

```
append(stream="order-123", expected_version=7,
       events=[PaymentCaptured(...)])  -> version 8, or concurrency error
state = fold(apply, initial_state, events[0..n])
```

Projections subscribe to the all-events stream in global position order and materialise read models (tables, search indexes, caches) optimised per query. Because projections are derived, a bug fix means rebuilding the projection by replaying history — powerful, and the reason event schemas must remain readable forever (upcasters transform old event versions on read). Snapshots store aggregate state at a version; loading reads the latest snapshot plus subsequent events. Snapshot every N events (say 100) bounds load time at the cost of snapshot storage and schema upkeep. Command handling loads the aggregate, validates invariants against derived state, and appends new events; it never updates a row. Systems: EventStoreDB/Kurrent is purpose-built; Kafka with compacted topics plus a database, or a Postgres table with `(stream_id, version)` unique constraint, are common hand-rolled stores.

## Worked example
Hypothetical: a lending aggregate accumulates 40 events over its life on average, but a few long-lived accounts reach 20,000 events. Replaying 20,000 events at 50,000 applies/sec takes 0.4 seconds per command — too slow for a hot path. Snapshotting every 200 events caps replay at 199 events (~4 ms) plus snapshot load. Storage: 10 million aggregates × 40 events × 500 bytes ≈ 200 GB of events, retained permanently; snapshots at 2 KB per aggregate add 20 GB if only the latest is kept. A new read model (say, exposure by region) is built by replaying 400 million events; at 200,000 events/sec projection throughput that is about 33 minutes — acceptable for a backfill, planned rather than improvised.

Global ordering deserves care: the event store assigns each appended event a position in the all-events stream, and projections checkpoint the last position they processed. That checkpoint, stored atomically with the projection's writes where possible, is what makes restart safe. If the checkpoint and the read-model update are not atomic, the projection must be idempotent — for example upserting by aggregate id and version — so reprocessing a slice of the log after a crash converges to the same read model instead of double-applying increments.

## Comparisons & trade-offs

| Aspect | Event sourcing | Current-state tables + audit log |
|---|---|---|
| History | Complete, first-class | Audit often incomplete or afterthought |
| New read models | Replay to build | Only if audit captured enough |
| Querying current state | Via projections only | Direct |
| Schema evolution | Events immutable; upcasters forever | Migrations rewrite rows |
| Debugging | Replay exact sequence | Reconstruct from logs |
| Complexity | High: projections, snapshots, versioning | Familiar CRUD |

## Failure modes & traps
- Event-sourcing everything, including reference data and CRUD admin screens where history has no value; the complexity tax is real.
- Events named as CRUD (`OrderUpdated` with a diff) instead of domain facts, losing intent and making projections guess.
- Mutable or deleted events to "fix" mistakes; corrections should be compensating events, or replay diverges from what projections saw.
- Projections without idempotency or position tracking: a restart re-applies events and double-counts.
- Personal data inside immutable events colliding with erasure duties; crypto-shredding (encrypt per subject, delete the key) is the usual answer.
- Aggregate boundaries drawn too large, so every command contends on one stream version.

## Interview follow-ups
**Q1: When is event sourcing worth it?** When history itself is a product/audit requirement (finance, healthcare, logistics), when temporal queries matter, or when many read models derive from the same facts. Not for simple CRUD.
**Q2: How do you fix a bug in a projection?** Fix the handler, reset its position, replay from the start (or a snapshot) into a fresh table, then swap. The event log makes this safe.
**Q3: How do commands enforce invariants with concurrent writers?** Expected-version appends: the loser gets a concurrency error, reloads, revalidates, and retries or rejects.
**Q4: Event schema needs a new field. Old events lack it.** Version the event type or add the field as optional; upcast old events on read with a sensible default. Never rewrite stored events.

## Cheat sheet
- State = fold over immutable events; appends use expected-version optimistic concurrency.
- Projections build read models from the global log; rebuildable by replay.
- Snapshots every N events bound aggregate load time.
- Upcasters handle old event versions; stored events never change.
- Compensating events correct mistakes; deletion breaks replay.
- Crypto-shredding addresses erasure of personal data in events.

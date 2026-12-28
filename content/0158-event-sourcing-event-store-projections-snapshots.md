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

## Deep dive — derivations, edge cases and decision rules

Event sourcing replaces a state lookup with a fold, so its costs derive from stream length. Loading an aggregate with $n$ events costs $O(n)$ event applications; snapshots every $S$ events bound replay to at most $S$ events at the price of storing snapshots and writing one every $S$ appends. The optimal snapshot interval balances write cost against load cost: if an aggregate is loaded $L$ times per $S$ events appended, snapshot overhead per load falls as $S$ grows while replay cost rises linearly, giving a square-root optimum in the ratio of snapshot write cost to per-event apply cost. Optimistic concurrency has a probabilistic derivation too: if commands arrive for one aggregate at rate $\lambda$ and each command's load-validate-append cycle takes $t$ seconds, the chance another command commits during your cycle is roughly $1 - e^{-\lambda t}$, so contention failures grow with both hot aggregates and slow command handling — and each retry replays the fold again.

$$
\text{state}_n = \text{apply}(\text{state}_{n-1}, e_n), \qquad \text{load cost} \le S \cdot c_{\text{apply}} + c_{\text{snapshot read}}, \qquad P(\text{conflict}) \approx 1 - e^{-\lambda t}
$$

Projection cost derives from the global log: a projection processing events at rate $\mu$ against a log growing at $\lambda$ keeps up only if $\mu > \lambda$, and rebuild time for history $H$ is $H / (\mu - \lambda)$ if it must also absorb live traffic, or $H/\mu$ into a fresh store swapped in at the end. Storage is append-only and permanent: total bytes equal events ever written times average event size, with no update-in-place reclamation, so event payload discipline (no embedded documents, no binary blobs) is a capacity decision. Upcasters add a per-read transformation chain whose length grows with event schema versions, making old-event replay progressively more expensive unless events are occasionally copied forward into a new stream format.

**Second worked example (hypothetical).** A hypothetical hotel-booking platform event-sources reservations: 6 million bookings/year, average 14 events each, 450 bytes/event, so the store grows by about 38 GB/year — cheap. The hot aggregate is not a booking but a property's room-night inventory if modelled as one stream per property: a large hotel receiving 300 booking commands/minute with a 40 ms load-append cycle has conflict probability $1 - e^{-5 \times 0.04} \approx 18\%$ per command, and retries amplify load exactly when the property is busiest. Splitting inventory per room-type per night cuts $\lambda$ per stream by two orders of magnitude and conflicts become negligible — aggregate boundary choice is a contention calculation. Sensitivity on snapshots: bookings rarely exceed 30 events, so snapshotting bookings at all is waste; a loyalty-points aggregate with 8,000 events loaded 50 times/day benefits from $S = 100$, capping replay at 100 applies (~2 ms) versus 8,000 (~160 ms). A new projection for revenue by channel must replay 5 years × 84 million events = 420 million events; at 250,000 events/sec that is 28 minutes into a fresh table — fine planned, painful during an incident if the projection is on the critical path.

Edge cases are about immutability colliding with reality. Personal data in events cannot be deleted without breaking replay, so crypto-shredding (per-subject encryption keys, delete the key) or keeping personal data outside events with only references inside must be designed before the first event is written, not retrofitted. A bug that wrote wrong events cannot be edited away; compensating events fix derived state but projections that already acted on the bad events (sent emails, charged cards) need their own remediation. Event schemas that embed derived values (a total computed by old buggy code) freeze the bug into history. Long-lived aggregates with thousands of events make command latency depend on snapshot freshness, and a snapshot schema change can force mass re-snapshotting. Finally, global ordering across aggregates is only as strong as the store's position assignment; projections assuming causal order across streams (order placed before payment captured) can break if events are published asynchronously per aggregate.

Decision rules: event-source only aggregates where history has product, audit or debugging value; keep CRUD elsewhere. Draw aggregate boundaries so per-stream command rate × cycle time stays well under 0.01 (conflict probability under ~1%). Snapshot only aggregates whose streams exceed a few hundred events, with $S$ around 100–500 tuned by load frequency. Budget projection rebuild time $H/\mu$ and rehearse it; if rebuild exceeds your recovery objective, add projection snapshots or parallelise by stream partition. Version events from day one, keep payloads small and free of personal data where possible, and treat compensating events plus upcasters as normal operations with runbooks.

### Sources

- [Martin Fowler on event sourcing](https://martinfowler.com/eaaDev/EventSourcing.html)
- [Microsoft Azure Architecture Center: event sourcing pattern](https://learn.microsoft.com/en-us/azure/architecture/patterns/event-sourcing)

## Cheat sheet
- State = fold over immutable events; appends use expected-version optimistic concurrency.
- Projections build read models from the global log; rebuildable by replay.
- Snapshots every N events bound aggregate load time.
- Upcasters handle old event versions; stored events never change.
- Compensating events correct mistakes; deletion breaks replay.
- Crypto-shredding addresses erasure of personal data in events.

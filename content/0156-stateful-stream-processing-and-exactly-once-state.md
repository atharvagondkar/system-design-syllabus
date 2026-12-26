---
title: Stateful stream processing and exactly-once state
group: 7 · Async & streaming
order: 156
---
# Stateful stream processing and exactly-once state

## Definition
Stateful stream processing keeps per-key state (counts, joins, session data, ML features) inside the streaming job, updated as events flow through, instead of querying an external database per event. Exactly-once state means that after a failure and recovery, the state reflects each input event's effect exactly once — no lost updates, no double-counted aggregates — typically achieved by atomically checkpointing operator state together with input offsets.

## Intuition
A stateless filter can crash and restart anywhere; replaying a few events is harmless. A running total cannot: replay double-counts, skipping loses money. The trick is to make state and progress a single atomic snapshot. If the snapshot says "offset 1,000,000 consumed and total = 42", recovery resumes from exactly there, and events after the snapshot are reprocessed against the snapshotted state — each event's effect lands once even though it may be processed twice.

## Diagram

```text
Stream --> Operator state (keyed, RocksDB) --> Output sink
Checkpoint barriers (Flink): snapshot state + offsets consistently
Restore: state snapshot + replay from checkpointed offsets
Exactly-once state + transactional sink = effectively-once output.
```

## How it works / Formal theory
Apache Flink uses Chandy–Lamport distributed snapshots: barriers flow through the stream; when an operator receives barriers from all inputs, it snapshots its state and forwards the barrier. Kafka Streams uses changelog topics: every state-store update is written to a compacted Kafka topic, and recovery replays the changelog; exactly-once processing (`exactly_once_v2` in Kafka Streams) wraps consume-process-produce in Kafka transactions so offsets, output records, and changelog writes commit atomically. State backends matter: heap state is fast but bounded by memory and checkpoint size; RocksDB state spills to disk, supports incremental checkpoints (only changed SST files upload), and is the default for large keyed state.

```
checkpoint cost ≈ state_size / snapshot_bandwidth   (full)
incremental: only files changed since last checkpoint
recovery time ≈ state_restore + replay of events since checkpoint
```

Checkpoint interval trades overhead against replay: checkpoint every 30s with 100 GB of incremental state changing 1% per interval uploads ~1 GB per checkpoint (~270 Mbps sustained) and bounds replay to 30 seconds of input. Exactly-once ends at the job boundary: writing to an external sink needs transactional or idempotent sinks (Kafka transactions, two-phase commit sinks, upserts keyed by primary key) or duplicates reappear downstream.

## Worked example
Hypothetical: a per-account velocity counter processes 80,000 events/sec with 50 million accounts; state per account is 200 bytes, so 10 GB total. Full checkpoints every minute to object storage at 500 MB/s effective take 20 seconds — a third of the time spent checkpointing. Switching to incremental RocksDB checkpoints with 2% churn uploads 200 MB per checkpoint, under a second. On failure, restore takes ~40 seconds plus replaying up to 60 seconds of input (4.8 million events) at catch-up speed 3× live rate, adding ~20 seconds. Total recovery ≈ 1 minute, during which lag grows by 4.8 million events and then drains. If the sink is a database upsert keyed by account_id with the window timestamp, re-emitted results overwrite rather than duplicate.

Savepoints differ from checkpoints: a savepoint is operator-triggered, retained until deleted, and used for planned upgrades, rescaling parallelism, or migrating state between clusters. Checkpoints are automatic, incremental, and discarded once superseded. Planning a stateful deploy means taking a savepoint, stopping the job, deploying new code that can read the old state schema, and restoring — a rehearsed procedure, not an improvisation during an incident.

## Comparisons & trade-offs

| Approach | State size | Recovery | Exactly-once scope |
|---|---|---|---|
| Flink + RocksDB checkpoints | TB-scale, incremental | Restore + replay since checkpoint | State + transactional sinks |
| Kafka Streams + changelog | Bounded by local disk | Changelog replay (standby replicas speed it) | Within Kafka via transactions |
| External DB per event | DB-sized | DB's problem | Only with transactional writes; latency cost |
| Stateless + downstream aggregation | None | Instant | Pushes problem downstream |

## Failure modes & traps
- Claiming exactly-once end-to-end while the sink is a plain HTTP POST or non-idempotent insert; duplicates return at the boundary.
- State TTL never configured: keys accumulate forever, checkpoints grow, recovery slows month by month.
- Huge state on heap backend causing GC pauses and checkpoint timeouts that cascade into restarts.
- Checkpoint storage on the same failure domain as the job; losing both means replaying from the beginning of retention.
- Non-deterministic processing (wall-clock reads, random IDs) making replay produce different state than the original run.
- Schema changes to state serializers without migration, so restored state cannot be read after deploy.

## Interview follow-ups
**Q1: How does a barrier snapshot avoid stopping the stream?** Operators snapshot when the barrier arrives and keep processing later records into the next checkpoint's state; alignment briefly buffers inputs that run ahead, which unaligned checkpoints avoid by snapshotting in-flight buffers too.
**Q2: Your job recovers but downstream sees duplicates. Why?** State and offsets were exactly-once, but the sink was not transactional/idempotent; records emitted before the crash were re-emitted after restore.
**Q3: Checkpoint duration keeps growing. Levers?** Incremental checkpoints, state TTL, smaller state (avoid storing raw events), faster snapshot storage, longer interval balanced against replay time.
**Q4: When is an external database the better state store?** When state must be queried by other services, shared across jobs, or updated transactionally with other data — accept per-event latency and DB load.

## Cheat sheet
- Exactly-once state = atomic snapshot of state + input offsets.
- Flink: barrier snapshots, RocksDB incremental checkpoints. Kafka Streams: changelog topics + transactions (EOS v2).
- Recovery time = state restore + replay since last checkpoint.
- Sinks need transactions or idempotent upserts, else duplicates at the boundary.
- Always set state TTL; unbounded key growth is the silent killer.
- Deterministic processing is required for replay to reproduce state.

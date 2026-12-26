---
title: Stream–table joins and materialised views
group: 7 · Async & streaming
order: 162
---
# Stream–table joins and materialised views

## Definition
A stream–table join enriches each event in a stream with reference data from a table (for example, joining an order event with the customer's current tier), where the table is itself a changelog stream materialised into a local store. A materialised view is the persisted result of a continuous query — a table maintained incrementally as inputs change, rather than recomputed per read. Kafka Streams' KStream/KTable duality and systems like Materialize and RisingWave are built on this idea: a table is the latest value per key of a stream, and a stream is the changelog of a table.

## Intuition
Every event usually needs context that lives elsewhere: who is this user, what is this product's category, is this card blocked. Querying a remote database per event adds latency and a failure dependency at stream rate. Instead, replicate the reference data into the stream processor as a materialised table, kept current by its own changelog, and join locally at memory speed. The database lookup becomes a local hash lookup; the cost is storing and updating the replica.

## Diagram

```
[Event stream] ----> [Stream task] ----> [Enriched events]
                          ^  local lookup
[Changelog topic] --> [Materialised table store]
```

## How it works / Formal theory
In Kafka Streams, a KTable is materialised from a compacted topic into a local state store (RocksDB), partitioned and co-located with the stream partitions it joins against — co-partitioning requires the stream and table to have the same partition count and key. A stream–table join is a left join evaluated at event arrival using the table's current value; later table updates do not re-emit past stream events (that is what stream–stream windowed joins or table–table joins do). GlobalKTables replicate the whole table to every instance, removing co-partitioning requirements at the cost of full replication per node.

```
join cost per event: O(1) local lookup (vs network RTT + DB load)
table size: distinct keys × (key + value + index overhead)
freshness: table lag = changelog consumer lag
```

Materialised views generalise this: define the view as SQL over streams/tables, and the engine maintains it incrementally (differential dataflow in Materialize tracks changes with multiplicities so updates and deletes propagate correctly). The hard parts are retractions — when an input row changes, the view must subtract the old contribution and add the new — and state size for joins and aggregations over large key spaces.

## Worked example
Hypothetical: a payments stream of 40,000 events/sec must attach merchant risk tier, updated a few hundred times per day across 2 million merchants. A per-event database lookup means 40,000 queries/sec and a 3 ms p99 added latency, plus a hard dependency. Materialising the merchant table locally: 2 million rows × ~300 bytes ≈ 600 MB per replica set, sharded across 20 stream tasks at 30 MB each. The changelog topic carries the few hundred daily updates, so table lag is under a second. Join latency drops to microseconds. The subtlety: a merchant whose tier changes at 10:00:05 affects events processed after the update arrives, not events with earlier timestamps processed late — the join uses processing-time table state, which must be acceptable to the risk team, or a temporal join (as-of event time, supported in Flink SQL) is required.

## Comparisons & trade-offs

| Join type | Semantics | State | Typical use |
|---|---|---|---|
| Stream–table | Enrich event with current table value | Table materialised locally | Reference-data enrichment |
| Stream–stream (windowed) | Match events within time window | Both sides' windowed events | Click→conversion, request/response |
| Table–table | Maintain joined table, emit changes | Both tables | Derived reference data |
| Remote lookup per event | Always freshest | None locally | Low rate, strict freshness |
| Global table | Full replica everywhere | Whole table per instance | Small dimension tables |

## Failure modes & traps
- Co-partitioning mismatch: stream and table partition counts differ, so keys land on different tasks and joins silently miss.
- Assuming the table is complete at startup; events processed before the table finishes restoring join against missing rows — gate processing on restoration or accept nulls.
- Table changelog lag making enrichment stale in ways nobody monitors.
- Unbounded table growth (every user ever) blowing local disk; set retention/TTL or filter to active keys.
- Expecting stream–table joins to re-emit when the table changes; they do not — that needs a different join type.
- Null handling: left join producing null enrichment that downstream treats as a real value.

## Interview follow-ups
**Q1: Stream–table vs stream–stream join for orders and shipments?** Shipments arrive as events matching earlier orders within days: windowed stream–stream, or materialise orders as a table and join shipment stream against it if orders are keyed and retained.
**Q2: Reference table is 500 GB. Still materialise?** Probably not per task; consider a remote cache tier, filtering to hot keys, or joining in a batch/stream hybrid. Local materialisation suits tables that fit comfortably sharded across the job.
**Q3: How do you handle a table update that must apply retroactively?** Reprocess: replay the stream from before the change with the corrected table, or emit correction events. Stream–table joins alone cannot rewrite history.
**Q4: What is a materialised view's advantage over a cache?** It is maintained by the dataflow, not by TTL luck; it supports arbitrary query shapes and is rebuildable from inputs.

## Cheat sheet
- Table = latest value per key of a changelog; stream = changelog of a table.
- Stream–table join: local O(1) lookup, evaluated at arrival, no re-emission on table updates.
- Co-partitioning: same key and partition count, or use a global table for small dimensions.
- Monitor table changelog lag; enrichment freshness depends on it.
- Temporal (as-of) joins when event-time correctness matters.
- Materialised views maintain query results incrementally, including retractions.

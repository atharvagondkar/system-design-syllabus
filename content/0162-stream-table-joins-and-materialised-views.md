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

## Deep dive — derivations, edge cases and decision rules

### Incremental maintenance and retraction algebra

A materialised view is a function $V = f(R_1, R_2, \ldots)$ maintained under change. The naive maintenance recomputes $f$ over all inputs; incremental maintenance applies only the delta. For a join $V = R \bowtie S$, the delta rule is $\Delta V = (\Delta R \bowtie S) \cup (R \bowtie \Delta S) \cup (\Delta R \bowtie \Delta S)$, where deltas carry signed multiplicities: an update is a retraction of the old row ($-1$) plus an insertion of the new row ($+1$).

$$\Delta V = (\Delta R \bowtie S) \cup (R \bowtie \Delta S) \cup (\Delta R \bowtie \Delta S)$$

The cost model follows directly: maintaining the view costs $O(|\Delta R| \cdot \text{fanout}_S + |\Delta S| \cdot \text{fanout}_R)$ per batch, which is why a stream–table join is cheap when the table changes rarely, and why a table–table join between two high-churn tables can be more expensive than the query it replaces.

Freshness has its own derivation. If the changelog consumer lags by $L$ seconds and table updates arrive as a Poisson process at rate $r$ per key, the probability that a given lookup reads a stale value is approximately $1 - e^{-rL}$ for that key.

### Second worked example (hypothetical)

Hypothetical: an ad-serving stream of 120,000 impressions/sec must attach campaign budget status from a table of 800,000 campaigns, updated whenever spend crosses thresholds — about 5,000 updates/sec at peak, far churnier than a typical dimension. Materialising locally costs $800{,}000 \times 200$ bytes $\approx 160$ MB logical, sharded over 40 tasks at 4 MB each: trivial. The join itself is not the problem; the changelog is. At 5,000 updates/sec the table topics add modest bandwidth, but each update must be applied by the owning task, and if budget status flips a campaign from active to exhausted, impressions already enriched in the last second were served against stale state. With table lag $L = 2$ s and a campaign receiving 500 impressions/sec, roughly 1,000 impressions are enriched with the pre-exhaustion status — at a hypothetical \$0.02 per impression, \$20 of overspend per exhaustion event, and with hundreds of campaigns exhausting daily, \$4,000–\$10,000/day. Sensitivity: cutting lag to 200 ms cuts overspend tenfold, while moving the check to a synchronous remote lookup at 120,000 queries/sec removes staleness but adds a hard dependency and tail latency to every impression. The usual resolution is hybrid: local materialised table for the common case, plus a fast-path invalidation channel for exhaustion events, accepting bounded overspend as a priced cost rather than pretending the join is exact.

### Edge cases and failure analysis

Restoration is the dangerous window: after a restart or rebalance, a task must rebuild its table from the changelog or a snapshot before its joins are trustworthy, and processing stream events during restoration silently produces null or stale enrichment that looks like valid output. Tombstones matter too — a deleted key must propagate as a tombstone, or compacted topics resurrect it. Clock semantics bite when event time and processing time diverge: a late event joined against today's table answers a different question than the one auditors ask, which is why temporal joins keep versioned table history and pay state proportional to versions retained. Skew concentrates both state and join load on the task owning a hot key, and no amount of task parallelism fixes a single key.

### Decision rules

Materialise locally when the sharded table fits comfortably in local disk with 3× headroom and changelog rate is below roughly 10% of stream rate. Prefer a global table only when the full table is under a few hundred megabytes per instance. Require a temporal join when correctness is defined as-of event time and lateness exceeds table-update intervals. Gate stream processing on restoration completion whenever null enrichment is worse than delayed enrichment. Monitor changelog lag as a first-class SLO with an alert tied to the staleness probability your use case tolerates, and price bounded staleness explicitly when the table is churny.

### Sources

- [Apache Kafka documentation](https://kafka.apache.org/documentation/)
- [Materialize documentation](https://materialize.com/docs/)

## Cheat sheet
- Table = latest value per key of a changelog; stream = changelog of a table.
- Stream–table join: local O(1) lookup, evaluated at arrival, no re-emission on table updates.
- Co-partitioning: same key and partition count, or use a global table for small dimensions.
- Monitor table changelog lag; enrichment freshness depends on it.
- Temporal (as-of) joins when event-time correctness matters.
- Materialised views maintain query results incrementally, including retractions.

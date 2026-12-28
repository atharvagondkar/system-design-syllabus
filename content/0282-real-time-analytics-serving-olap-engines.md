---
title: Real-time analytics serving (OLAP engines)
group: 14 · Data engineering for systems
order: 282
---
# Real-time analytics serving (OLAP engines)

> 14.2 Serving data & ML features · Priority P1

## Definition

Real-time OLAP engines — Apache Druid, Apache Pinot, ClickHouse, Rockset-style systems — serve analytical queries (filter, group-by, aggregate over billions of rows) with sub-second latency on data that arrived seconds ago. They combine columnar storage, aggressive indexing and pre-aggregation, segment-based storage, and scatter-gather query execution. This is the serving layer behind user-facing analytics dashboards, observability explorers, and operational metrics products.

## Intuition

A warehouse optimises for complex queries over huge history in seconds-to-minutes; an OLAP serving engine optimises for simple-shaped queries (few dimensions, aggregations, recent time ranges) at high concurrency in milliseconds. The intuition: constrain the query shape, index everything relevant, keep hot data in memory-mapped columnar segments, and parallelise across shards so no single machine scans much.

## Diagram

```
[Event stream] --> [OLAP segments: columnar] --> [Real-time queries]
        pre-aggregation + sketches; exact heavy queries to warehouse
```

## How it works / Formal theory

Ingestion consumes Kafka streams and/or batch loads into **segments**: immutable columnar chunks covering a time interval (hour/day) and shard. Within a segment, columns are dictionary-encoded and compressed; bitmap/inverted indexes on dimension columns let filters skip most rows; numeric columns support fast vectorised aggregation. Druid and Pinot roll up at ingestion (pre-aggregating rows sharing dimension values), trading raw fidelity for size; ClickHouse keeps row-level detail with sparse primary indexes and materialised views. Queries scatter to segment holders (historicals/brokers), each returns partial aggregates, broker merges:

```
query latency ~= max over shards(segment scan) + merge; tail = slowest shard
rows scanned after index pruning << rows stored; pruning ratio is the game
segment count growth: compaction/merging rewrites small segments into large
freshness: stream ingestion visible in seconds; segment handoff to deep storage
```

Capacity maths: stored bytes after compression/rollup (often 5–20x smaller than raw JSON), query concurrency × rows-scanned-per-query determines CPU fleet; replication factor 2–3 for availability. Tiering keeps recent segments on fast local SSD/memory and older on object storage with slower queries. Approximate query features — HyperLogLog distinct, quantile sketches, sampling — are first-class because exactness over billions of rows is rarely worth 10x latency.

## Worked example

Hypothetical: user-facing analytics for a SaaS product: 500M events/day ingested, customers query their own tenant's funnels and counts over 90 days, 2,000 concurrent dashboard queries at peak, p95 target 500 ms. Design: Pinot/Druid-style ingestion from Kafka partitioned by tenant hash; segments by day; rollup on (tenant, event_type, country, platform) with count/sum metrics and HLL for distinct users. Hypothetical sizing: raw 500M × 400 B = 200 GB/day; columnar+rollup at 10x reduction ≈ 20 GB/day; 90 days ≈ 1.8 TB, ×2 replication 3.6 TB across, say, 12 historical nodes — comfortable. Tenant filter prunes via bitmap index to one tenant's slice; time filter prunes segments. The dangerous query is the unfiltered cross-tenant scan by an internal user — governed by query quotas, timeouts, and a separate warehouse path for ad-hoc analysis.

## Comparisons & trade-offs

| System style | Ingestion | Query strength | Trade-off |
| --- | --- | --- | --- |
| Druid | Streaming + batch, rollup | Time-series group-by, high concurrency | Raw rows lost in rollup |
| Pinot | Streaming + batch, upserts | User-facing, filtered lookups | Operational complexity |
| ClickHouse | Batch/micro-batch inserts | SQL flexibility, joins-ish, speed | Real-time freshness needs care |
| Warehouse (Snowflake/BQ) | Batch/micro-batch | Complex SQL, huge history | Latency/concurrency cost |
| Elasticsearch | Streaming | Text + aggregations | Heavy, costly for pure OLAP |

## Failure modes & traps

- **High-cardinality dimensions** (user_id, URL) exploding rollup and index size; keep them out of rollup keys or accept row-level storage costs.
- **Segment explosion**: tiny segments from frequent commits make queries fan out over thousands of files; compaction jobs are mandatory, not optional.
- **Tail latency from scatter-gather**: one slow shard/segment sets p99; replicate hot segments, set per-query timeouts with partial-result policy.
- **Unbounded queries**: no time filter, cross-tenant scans; enforce mandatory filters, quotas, and kill switches at the broker.
- **Freshness gaps during segment handoff** or ingestion lag spikes silently showing stale dashboards; expose data-as-of and lag metrics.
- **Update/delete difficulty**: immutable segments make GDPR erasure and corrections expensive; design tombstones, reingestion, or tenant-partitioned segments.
- Using OLAP serving for transactional lookups or complex joins it was not built for.

## Interview follow-ups

**Q: Druid/Pinot vs ClickHouse for a dashboard product?** A: Streaming-first freshness and rollup favour Druid/Pinot; SQL flexibility and row-level detail favour ClickHouse. Decide by freshness SLA, update needs, and query shape.
**Q: How do you scale query concurrency?** A: More replicas of segments, broker caching of popular query results, rollups to cut scan size, admission control per tenant.
**Q: Exact distinct users over 90 days, fast?** A: HLL sketches merged across segments (~1% error) or precomputed daily distinct sets for small tenants; exact over billions is a warehouse query.
**Q: Late data into real-time OLAP?** A: Streaming ingestion accepts within segment window; later corrections via reingested segments or upsert-capable engine (Pinot), with restatement policy.
**Q: Multi-tenancy isolation?** A: Tenant as partition/filter dimension, per-tenant quotas, optionally dedicated segments/nodes for whale tenants.

## Operational notes

Operationally, ingestion lag, segment count, query latency by tenant, and cache hit rate belong on one dashboard, because a freshness complaint and a latency complaint often share a root cause in compaction backlog or an overloaded historical node. Capacity reviews should track bytes ingested per day after rollup, not raw event volume, since retention multiplied by replication is what the fleet must actually hold; growth in dimension cardinality shows up there before it shows up as an outage.

## Deep dive — derivations, edge cases and decision rules

Scatter-gather latency is a maximum, not an average, and maxima have unforgiving statistics. If a query fans out to $S$ shards and each shard independently has probability $q$ of being slow — a compaction pause, a noisy neighbour, a cold segment — the probability the query hits at least one slow shard is $1 - (1-q)^S$, which grows toward certainty as fan-out rises even when individual shards look reliable. Scan cost per shard is bytes actually read after pruning divided by effective bandwidth, so the pruning ratio, the fraction of stored bytes a query touches, is the true capacity variable: fleet CPU is roughly query rate multiplied by rows scanned per query, not rows stored.

$$
P(\text{at least one slow shard}) = 1 - (1-q)^S, \qquad \text{CPU demand} \approx \lambda_q \times \text{rows scanned per query}
$$

Segment sizing trades the same quantities against each other. Small segments make ingestion and handoff nimble but multiply per-segment overhead — dictionary lookups, index probes, merge work — by segment count on every query. Large segments amortise overhead and compress better but make compaction rewrites and late-data corrections expensive, and a single hot segment cannot be split across nodes to share load. The optimum sits where per-query segment overhead is a small fraction of scan time while compaction still finishes inside the freshness budget.

**Second example (hypothetical).** An observability product ingests 2 billion events per day and serves 800 dashboard queries per second at peak, each fanning out to 48 shards. If each shard has a 0.1% chance of a slow response on a given query, $1 - 0.999^{48} \approx 4.7\%$ of queries hit a straggler, so p95 latency is set by straggler behaviour, not median shard speed. Suppose pruning leaves 2 million rows scanned per query; CPU demand is $800 \times 2 \times 10^6 = 1.6$ billion row-scans per second, and at a hypothetical 50 million rows per core-second that is about 32 cores of pure scan before merge and overhead. Sensitivity check: doubling shards to 96 to halve per-shard scan raises straggler probability to about 9.2%, so p95 can worsen while median improves; halving rows scanned via a better rollup or tenant index halves CPU demand outright, which is why pruning work usually beats adding nodes. If $q$ doubles during compaction windows, straggler-hit queries approach 9% at the original fan-out, arguing for compaction throttling during peak query hours.

Edge cases beyond segment explosion: a single whale tenant whose segments are hot enough to saturate one node while the fleet idles, needing tenant-aware placement rather than uniform hashing; dictionary encoding collapsing when a dimension's cardinality explodes, so the column silently stops compressing and scan cost jumps; approximate top-k merging, where each shard returns its local top results and the global winner, ranked eleventh everywhere, is dropped; query cancellation that stops the broker waiting but leaves shards scanning, so timed-out queries keep consuming the fleet; replica divergence where a query reads a segment version that has not yet received a correction, returning pre-restatement numbers nondeterministically; and ingestion backpressure during traffic spikes, where freshness lag and query load peak together because both are driven by the same incident.

Decision rules: if p95 is straggler-dominated, then reduce fan-out, replicate hot segments, or set deadlines with partial results, because adding shards worsens the maximum. If rows scanned per query is the CPU driver, then invest in rollups, indexes, and mandatory filters before fleet size, because pruning divides demand while nodes only add supply. If corrections and erasures are frequent, then favour upsert-capable engines or tenant-partitioned segments, because immutable segment rewrites price every correction at segment size. If one tenant dominates load, then isolate it onto dedicated nodes or segments, because uniform placement converts its popularity into everyone's tail latency. If query shapes are unbounded ad-hoc SQL, then route them to a warehouse, because OLAP serving engines earn their speed from constrained shapes.

### Sources

- [Apache Druid documentation — architecture and segment design](https://druid.apache.org/docs/latest/design/architecture/)
- [Apache Pinot documentation — architecture](https://docs.pinot.apache.org/basics/architecture)

## Cheat sheet

- Columnar segments + bitmap indexes + rollup + scatter-gather = sub-second aggregates.
- Pruning ratio decides latency: time and tenant filters first.
- Rollup trades raw fidelity for size/speed; sketches for distinct/quantiles.
- Compact small segments; replicate hot ones; tail shard sets p99.
- Enforce query governance: mandatory filters, timeouts, per-tenant quotas.
- Freshness in seconds via Kafka ingestion; show data-as-of to users.

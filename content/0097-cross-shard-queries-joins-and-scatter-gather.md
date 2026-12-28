---
title: Cross-shard queries, joins and scatter–gather
group: 5 · Databases
order: 97
---
# Cross-shard queries, joins and scatter–gather

> 5.2 Replication & partitioning · Priority P1
## Definition

A cross-shard query is any query whose data lives on more than one shard: joins between entities sharded by different keys, aggregations over all tenants, or lookups by a non-shard-key attribute. Scatter–gather is the execution pattern: fan the query out to all (or many) shards in parallel, then merge partial results at a coordinator. It works, but its cost, latency, and failure behaviour differ fundamentally from single-shard queries, so mature sharded designs minimise cross-shard operations by key choice, denormalisation, and pushing global queries to purpose-built systems.

## Intuition

Asking one branch office a question is a phone call. Asking every branch and combining answers is a conference call where the slowest branch sets the pace, one branch being closed means an incomplete answer, and sorting the combined results means collecting everyone's list first. Scatter–gather is exactly that conference call, repeated per query. Occasionally necessary — a global leaderboard, an admin search — but if every user request convenes all shards, you have paid distributed-systems costs to build something slower than the single database you started with.

## Diagram

```text
Query (no shard key) --> Coordinator --scatter--> Shard 1..N
                                            <--gather-- partial results
Coordinator merges/sorts/limits; slowest shard sets latency (tail).
Cross-shard join: denormalise, replicate small table, or join in app.
```

## How it works

**Latency maths.** Scatter–gather latency is the maximum over shards, so tail latency compounds: if each shard has p99 = 50 ms and you query 32 shards, the probability at least one exceeds 50 ms is 1 − 0.99^32 ≈ 27%. The p99 of the fan-out is far worse than per-shard p99, and grows with shard count. Mitigations: hedged requests, partial results with deadlines, caching, and keeping fan-out off the user-facing hot path.

```
P(at least one shard slow) = 1 - (1 - p)^k    k = shards queried
k=32, p=1%  -> 27.5% of queries hit a >p99 shard
k=100, p=1% -> 63.4%
```

**Merging semantics.** Global ORDER BY ... LIMIT n requires each shard to return its top n, then merge — correct but transfers k*n rows. Global aggregates (SUM, COUNT) merge trivially; AVG needs sum+count pairs; percentiles and distinct counts need sketches (t-digest, HyperLogLog) or approximation. Joins across shards mean shipping one side's rows to the coordinator or to the other shards — feasible for small dimension tables (broadcast join), ruinous for large-large joins.

**Secondary indexes across shards.** Looking up by email when sharded by user_id requires either scatter-gather (query every shard's local index) or a global secondary index: a separate sharded-by-email mapping table maintained via CDC/dual write, with its own consistency lag. DynamoDB global secondary indexes and Vitess lookup tables are this pattern productised. Every global index is another distributed system to keep in sync.

**Avoidance by design.** Co-locate data joined together under one shard key (orders and items under customer_id; messages under conversation_id). Denormalise the joined attributes onto the row (author name on post). Maintain materialised read models for global queries (search index, analytics warehouse, leaderboard service). Reserve scatter–gather for admin, batch, and low-QPS paths where its cost is acceptable, with timeouts and partial-result semantics stated explicitly.

**Transactions across shards.** Atomic multi-shard writes need 2PC (blocking, coordinator failure modes) or sagas (eventual, compensations). Most sharded designs structure aggregates so one business transaction touches one shard; cross-shard flows become asynchronous with idempotent steps.

**Partial failure semantics.** With k shards, some shard is often slow or down. Decide per query: fail the whole request, return partial results flagged incomplete, or serve from replicas/cache. Silent partial results are a correctness bug; labelled partial results are a product decision.

## Worked example (hypothetical)

Hypothetical: an e-commerce platform sharded by customer_id across 64 shards. "My orders" is single-shard and fast. Then product asks for a seller dashboard: orders by seller, sharded by customer — a 64-way scatter–gather per dashboard load. At 200 dashboard loads/sec, that is 12,800 shard queries/sec of pure fan-out, with p99 set by the slowest of 64 shards. Better: stream order changes via CDC into a seller-keyed read model (another table/store partitioned by seller_id), so the dashboard reads one partition; accept seconds of lag, displayed honestly. Admin global search by order_id goes to a lookup index mapping order_id → customer_id → shard. The pattern to state in interviews: identify the cross-shard query, then either re-key, denormalise, build a read model, or explicitly budget scatter–gather with deadlines and partial-result rules.

## Comparisons & trade-offs

| Approach | Latency | Freshness | Cost | Best for |
|---|---|---|---|---|
| Scatter–gather | Max of k shards | Current | k queries per request | Rare admin/global queries |
| Global secondary index | Single lookup + fetch | Lagged by sync | Index storage + sync | Lookup by alternate key |
| Read model (CDC-fed) | Single partition | Seconds lag | Duplicate store + pipeline | Dashboards, search, feeds |
| Denormalised columns | Single shard | Write-maintained | Storage + update fan-out | Joined attributes on hot path |
| Co-location by key | Single shard | Current | Constrains key choice | Naturally grouped entities |

## Failure modes & traps

- **Fan-out on the hot path:** every user request querying all shards; latency and load scale with shard count.
- **Tail-latency blindness:** quoting per-shard p99 while users experience max-of-k.
- **Silent partial results** when shards time out, presented as complete answers.
- **Global ORDER BY/LIMIT done naively** transferring huge intermediate results to the coordinator.
- **Cross-shard joins of large tables** shipping gigabytes to merge in application memory.
- **Global index sync lag ignored:** lookups missing newly created records with no fallback path.

## Interview follow-ups

**Q: Why is scatter–gather latency worse than per-shard latency?** A: It is the maximum over k shards; with k=32 and per-shard p99, ~27% of queries include a beyond-p99 shard, so tails compound with fan-out.

**Q: How do you support lookup by a non-shard key?** A: Global secondary index/lookup table maintained via CDC, or scatter-gather if rare; the index trades sync lag and storage for single-shard routing.

**Q: Cross-shard join options?** A: Co-locate by key design, denormalise attributes, broadcast small dimension tables, or move the query to a read model/warehouse; large-large online joins are the thing to avoid.

**Q: Partial results when a shard is down?** A: Decide explicitly per query — fail, degrade with labelled incompleteness, or serve cached/replica data; never silently pretend completeness.

**Q: Global top-10 across shards?** A: Each shard returns its top 10, coordinator merges; correct because any global top-10 row is in its shard's top 10, at k*10 rows transferred.

## Deep dive — derivations, edge cases and decision rules

Scatter–gather cost has three multiplicative terms: fan-out load, tail latency, and merge volume. Load is simplest: a query fanning out to $k$ shards at rate $Q$ generates $kQ$ shard queries, so a seemingly trivial 100 QPS admin endpoint over 128 shards is 12,800 shard QPS — comparable to the entire user-facing workload it was supposed to be negligible beside. Tail latency follows from order statistics: if per-shard latency has CDF $F(t)$, the maximum of $k$ independent shards has CDF $F(t)^k$, so the median fan-out latency sits at the per-shard percentile $0.5^{1/k}$; for $k = 64$ that is the 98.9th percentile of a single shard. In other words, the *typical* scatter–gather query experiences what a single-shard query experiences only 1% of the time, and the fan-out p99 corresponds to per-shard percentile $0.99^{1/64} \approx 99.98\%$, deep into territory dominated by GC pauses, compaction, and noisy neighbours. Global `ORDER BY ... LIMIT n` transfers $kn$ rows; exact distinct counts/percentiles need sketches (HyperLogLog: about 0.8% error at $m = 16{,}384$ registers).

$$F_{max}(t) = F(t)^k, \qquad \text{median fan-out} = F^{-1}\!\left(0.5^{1/k}\right), \qquad \text{load} = kQ$$

**Second worked example (hypothetical).** Consider a ride-hailing platform sharded by city across 48 shards, unlike the e-commerce seller dashboard above. Operations wants a live global count of active drivers and the top 20 cities by surge multiplier, refreshed every 5 seconds for a wall display — only 0.2 QPS, so fan-out load is $48 \times 0.2 \approx 10$ shard QPS, negligible. Latency is the issue: per-shard p50 is 8 ms, p99 is 60 ms, p99.9 is 400 ms. The median refresh waits for the slowest of 48, around the per-shard 98.6th percentile, roughly 45 ms — fine. But about 1% of refreshes exceed the per-shard 99.98th percentile, plausibly over a second, and with a 2 s deadline roughly a few refreshes per hour return partial data missing several cities. City shard sizes vary 100x, so the largest shard systematically dominates the max; pre-aggregating per-city counters every few seconds removes fan-out entirely, bounding staleness at the aggregation interval. If instead the query were a per-request user feature at 5,000 QPS, fan-out would be 240,000 shard QPS and no deadline tuning would save it; only a read model would.

**Edge cases and failure analysis.** Partial results are semantically treacherous for aggregates: a `SUM` missing 3 of 48 shards is not "approximately right" if the missing shards are the largest cities — bias correlates with shard size and load, because the shards most likely to time out are the busiest. Retries amplify fan-out: retrying a timed-out scatter–gather query re-queries all $k$ shards, including the 47 that answered, doubling load precisely during distress; retry only the missing shards, with jitter. Large merges threaten coordinator memory: $k=128$, $n=1000$, 2 KB rows is 256 MB per query. Global secondary indexes maintained by CDC have a read-your-writes hole: a just-created record may not be findable by its alternate key for the sync lag duration, so lookup paths need a fallback (check the primary shard if the user context supplies it) or the product must tolerate "not found yet". Cross-shard joins via broadcast fail when the "small" dimension table grows: a broadcast join shipping a 500 MB dimension to 64 shards per query is a self-inflicted denial of service.

**Decision rules.** Budget scatter–gather explicitly: allow it on user-facing paths only if $kQ$ stays under roughly 5–10% of total shard query capacity and $k$ is at most a few dozen; beyond that, build a CDC-fed read model or global index. Set a deadline at about the fan-out p95 you can tolerate, return labelled partial results only where the product semantics allow incompleteness, and never for money, inventory, or permission checks. Cap merge volume: require $kn$ rows under a fixed budget (for example 10,000 rows) by pushing limits and filters into shards, and use sketches when relative error of about 1% is acceptable for counts/percentiles. Build a global secondary index when alternate-key lookups exceed roughly 1% of query volume or need single-shard latency, accepting and monitoring its sync lag with an alert threshold (for example 10 s). Revisit the shard key itself if more than about 10% of production queries lack it — at that point the key, not the query layer, is the defect.

### Sources

- [Elasticsearch Reference](https://www.elastic.co/guide/en/elasticsearch/reference/current/index.html)
- [Vitess documentation](https://vitess.io/docs/)

## Cheat sheet

- Cross-shard = conference call: latency is max-of-k, failures are partial.
- Avoid by co-location, denormalisation, CDC read models, global indexes.
- Budget scatter–gather explicitly: deadlines, partial-result semantics, low QPS.
- Aggregates merge with sketches for percentiles/distinct counts.

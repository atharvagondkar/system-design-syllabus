---
title: Trade-off cheat-sheet: fan-out, caching and storage picks
group: 16 · Case playbooks & pattern recognition
order: 314
---
# Trade-off cheat-sheet: fan-out, caching and storage picks

## Definition
This cheat sheet covers three recurring picks: fan-out strategy (push on write, pull on read, or hybrid), caching placement and policy, and storage engine selection per access pattern. Each pick is a function of measurable quantities — follower distribution, read/write ratio, key skew, query shape, payload size — so the sheet is organised as decision rules with thresholds rather than product preferences. Stating the quantity that flips the decision is what makes the answer engineering rather than opinion.

## Intuition
Fan-out, caching, and storage are all the same underlying trade: pay at write time or pay at read time, in exchange for latency, freshness, or cost. Fan-out on write precomputes timelines so reads are trivial; fan-out on read computes at view time so writes are trivial. Caches precompute answers for hot keys; indexes precompute query paths. Every pick moves work to where the ratio of reads to writes makes it cheapest.

## Diagram

```
Fan-out: push (fast read) vs pull (cheap write) -> hybrid by followers
Cache:   cache-aside vs write-through;  Storage: by access pattern
```

## How it works / Formal theory
Fan-out decision: compare write amplification against read cost.

```
write fan-out cost/day  = posts/day × followers/post (timeline inserts)
read fan-out cost/day   = feed reads/day × followees scanned
hybrid: push for normal users, pull-merge celebrity posts at read time
rule: if followers >> reads-per-post, pull; celebrity threshold often 10k-1M followers
```

Caching decision: cache when read skew is high and staleness is tolerable. Layers: browser/CDN for public static or semi-static content, edge/API cache for hot GETs, application cache (Redis/Memcached) for computed objects and sessions, database buffer pool underneath. Policies: cache-aside (default), write-through (consistency, write latency), write-back (speed, durability risk), refresh-ahead for predictable hot keys. TTLs encode the staleness budget; invalidation on write for correctness-sensitive entries; negative caching for missing keys; request coalescing/stampede protection (locks, probabilistic early refresh) for hot-key expiry.

Storage decision by access pattern: relational (Postgres/MySQL) for invariants, joins, and moderate scale — the default until proven insufficient. Key-value (DynamoDB/Cassandra/Redis) for high-throughput point lookups with known keys. Document for nested aggregates fetched whole. Wide-column for time-series-ish appends at huge scale. Search index (Elasticsearch/OpenSearch) for relevance and filters. Object storage for blobs with metadata in a database. Columnar/warehouse (BigQuery/Snowflake/ClickHouse) for analytics scans. Graph only when traversal depth is the query. Each additional store adds operational and consistency cost, so the burden of proof is on adding one.

## Worked example
Hypothetical social app: 10M DAU, 5M posts/day, median followers 120, top 0.01% accounts have over 1M followers. Pure push: 5M × 120 = 600M timeline inserts/day ≈ 7k/s average — feasible — but one celebrity post creates 5M inserts, a burst that delays everyone. Hybrid: push below 50k followers, pull-merge above; celebrity posts are fetched at read time and merged, bounding write bursts. Feed reads 100M/day served from Redis timelines (capped at 800 entries, ~few KB each) with cache-aside fallback to the store. Posts live in a sharded relational/KV store by author; media in object storage behind CDN; search in an index fed by CDC. Each pick cites its ratio.

## Comparisons & trade-offs
| Decision | Option A | Option B | Flip condition |
|---|---|---|---|
| Fan-out | push on write: fast reads | pull on read: cheap writes | followers vs reads/post; celebrity tail |
| Cache policy | cache-aside: simple, stale window | write-through: consistent, slower writes | staleness tolerance |
| Cache layer | CDN/edge: cheapest, public only | app cache: private, flexible | personalisation, TTL |
| Primary store | relational: invariants, joins | KV/wide-column: scale, point access | write QPS, query shape |
| Blobs | object storage + CDN | database BLOBs | almost always object beyond small size |
| Analytics | warehouse/columnar | query the OLTP store | scan volume vs freshness |
| Counters | sharded/CRDT eventual | single-row atomic | contention on hot key |
| Queue vs stream | queue: task semantics | log/stream: replay, fan-out consumers | need for reprocessing |

## Failure modes & traps
Pure push fan-out without a celebrity plan melts on the first viral account. Caching without a staleness budget or invalidation story serves wrong prices and permissions. Cache stampede on hot-key expiry takes the database down at the worst moment. Choosing Cassandra/DynamoDB for data needing ad-hoc joins, or a relational store for 500k writes/s of append-only events, mismatches engine to access pattern. Storing blobs in the primary database bloats backups and buffer pool. Adding a store per feature without CDC/consistency planning creates divergent copies nobody owns.

## Interview follow-ups
**Q: Fan-out threshold for celebrities?** A: Where one post's inserts threaten write capacity or freshness SLO — often 10k-1M followers; derive from insert rate, not folklore.
**Q: Cache invalidation strategy?** A: TTL for tolerable staleness, explicit invalidation/versioned keys for correctness, negative caching, stampede protection on hot keys.
**Q: Postgres or DynamoDB for user profiles?** A: Postgres until write scale or multi-region active-active forces KV; profiles need occasional queries and constraints.
**Q: Where do counters live?** A: Sharded counters in cache/KV with periodic flush; billing-grade counts in a ledger instead.
**Q: How many stores is too many?** A: Each needs an owner, backup, and consistency story; add only when access pattern clearly mismatches existing stores.

## Deep dive — derivations, edge cases and decision rules

### Cache hit ratio under skewed access
Caching pays when access is skewed. Under Zipf-like popularity where the $i$-th most popular item receives share proportional to $i^{-\alpha}$, caching the top $K$ of $N$ items captures approximately:

$$h(K)\approx\frac{\sum_{i=1}^{K} i^{-\alpha}}{\sum_{i=1}^{N} i^{-\alpha}}$$

For $\alpha=1$, $N=10$ million, and $K=100{,}000$ (top $1\%$), hit ratio is roughly $\ln(100{,}000)/\ln(10{,}000{,}000)\approx11.5/16.1\approx71\%$. Doubling cache to $200{,}000$ items raises it only to about $76\%$, showing diminishing returns. Database load after caching is $(1-h)\lambda$, so moving hit ratio from $90\%$ to $95\%$ halves database traffic, while moving from $50\%$ to $55\%$ barely matters. Fan-out has the same skew structure: total timeline inserts equal posts multiplied by follower counts, and a power-law follower distribution means a tiny fraction of authors generate most inserts. Storage picks follow access shape similarly; point lookups reward key-value stores, range scans reward ordered indexes, and full scans reward columnar layout because each avoids reading irrelevant bytes.

### News aggregator, varying read-to-write ratio
Consider a hypothetical news aggregator with $40$ million daily readers, $200{,}000$ articles/day, and each reader opening $25$ articles. Reads total $1$ billion/day, about $11{,}574$ QPS average and perhaps $35{,}000$ QPS at peak. Writes are negligible by comparison. If the top $20{,}000$ articles attract $80\%$ of reads, caching those article bodies at $50$ KB each needs only $1$ GB, yet removes most origin load. Sensitivity to skew is decisive: if personalisation fragments attention so the top $20{,}000$ articles attract only $25\%$ of reads, the same cache leaves $75\%$ of peak traffic, about $26{,}000$ QPS, hitting the origin. Fan-out choice flips with ratio too. Precomputing personalised front pages for $40$ million users at $2$ KB each writes $80$ GB per refresh cycle; refreshing hourly is $1.92$ TB/day of writes to serve reads that might be cached more cheaply. If only $10\%$ of users open the app on a given day, pull-on-read with caching wins; if $90\%$ open it repeatedly, precomputation becomes attractive.

### Operational traps behind tidy picks
Cache stampedes occur when a hot key expires and thousands of requests rebuild it simultaneously. Negative caching without short TTLs hides newly created content. Write-through caches can become the bottleneck if every write updates cache and database serially. Fan-out on write creates write bursts during viral events exactly when the system is busiest. Hybrid fan-out needs a merge path that deduplicates celebrity posts already pushed to some followers. Storage engines chosen for peak scale impose operational costs at ordinary scale: compaction, rebalancing, and backup expertise. Object storage is cheap for blobs but poor for mutable metadata. Search indexes lag primary stores, so recently deleted content may remain discoverable. Each additional store also needs deletion propagation for privacy compliance.

### Flip conditions stated as thresholds
If the top $1\%$ of keys attract over $70\%$ of reads, then cache-first design is justified; if they attract under $30\%$, then invest in origin scaling or precomputation instead. If hit ratio improvement from $90\%$ to $95\%$ halves database load, then fund cache memory before database replicas. If an author has more followers than the system can insert within the freshness SLO, then pull-merge that author at read time. If reads per precomputed artefact fall below one before it expires, then stop precomputing it. If a query pattern needs joins or ad-hoc filters weekly, then keep a relational store in the architecture even at large scale. If blobs exceed roughly $1$ MB or dominate database size, then move them to object storage behind a CDN. If a second store cannot name its owner, backup, and deletion story, then do not add it yet.

Cache warming after deploys or failovers deserves explicit planning. A cold cache can send peak traffic straight to the origin, recreating the outage the cache was meant to prevent. Gradual traffic shifting, prewarming hot keys, and request coalescing during warmup keep hit ratio recovery from becoming a second incident.

### Sources
- [Redis documentation](https://redis.io/docs/latest/)
- [Apache Cassandra documentation](https://cassandra.apache.org/doc/latest/)

## Cheat sheet
- Push vs pull: compare posts×followers against reads×followees; hybrid for celebrity tail.
- Cache-aside default; TTL = staleness budget; coalesce hot-key refreshes.
- Relational default; KV for point-lookup scale; object+CDN for blobs; columnar for scans.
- Every extra store must justify operational + consistency cost.
- State the measured ratio that flips each decision.

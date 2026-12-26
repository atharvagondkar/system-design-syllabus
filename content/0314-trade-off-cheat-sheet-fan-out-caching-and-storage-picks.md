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

## Cheat sheet
- Push vs pull: compare posts×followers against reads×followees; hybrid for celebrity tail.
- Cache-aside default; TTL = staleness budget; coalesce hot-key refreshes.
- Relational default; KV for point-lookup scale; object+CDN for blobs; columnar for scans.
- Every extra store must justify operational + consistency cost.
- State the measured ratio that flips each decision.

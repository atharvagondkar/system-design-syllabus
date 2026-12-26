---
title: Read replicas and read scaling
group: 5 · Databases
order: 93
---
# Read replicas and read scaling

> 5.2 Replication & partitioning · Priority P0
## Definition

Read replicas are follower copies of a database that serve read queries, spreading read load across multiple nodes while writes continue to go to the single leader. Read scaling via replicas works when the workload is read-heavy, reads tolerate replication lag, and the leader's write capacity is not the bottleneck. It is usually the first scaling lever after indexing and caching because it requires no application data-model change — but it has firm limits: replicas do not increase write throughput, each replica adds lag and operational surface, and routing reads safely is an application responsibility.

## Intuition

If one librarian both writes new catalogue entries and answers all questions, the queue is mostly question-askers. Adding assistant librarians who receive copies of every new entry lets questions spread out, while entries still go through the head librarian to keep the catalogue coherent. Assistants are always slightly behind on the newest entries, so questions about something just added must go to the head. And if the bottleneck is actually the rate of new entries, hiring more assistants does nothing — you need more head librarians, each owning part of the catalogue, which is sharding.

## Diagram

```text
Writes --> Primary --replication--> Replica 1 --+
                              --> Replica 2 --+--> read traffic
                              --> Replica 3 --+
Cache in front absorbs hot reads; replicas scale cache-miss reads.
Watch lag: stale reads, and failover promotes a replica (fencing).
```

## How it works

**The scaling arithmetic.** Suppose reads:writes = 20:1 and one node handles 10,000 operations/sec mixed. Moving reads to k replicas gives roughly k x (per-replica read capacity) total read throughput, minus replication apply load each replica must also perform. The leader still executes all writes plus the cost of shipping WAL to k followers. Diminishing returns arrive via leader network/CPU for replication, connection counts, and the fact that hot data fits in cache everywhere while cold reads still hit disk on whichever replica serves them.

```
total_read_capacity ≈ k x replica_read_capacity x (1 - apply_overhead)
write_capacity      ≈ leader only, unchanged by k
useful while: reads >> writes AND lag tolerance > typical lag
```

**Routing.** The application or a proxy (PgBouncer in transaction mode does not split reads by itself; ProxySQL, RDS endpoints, or app-level routing do) decides per query: writes and read-your-writes-sensitive reads to leader, tolerant reads to replicas. Routing must also handle replica health and lag: a replica 60 seconds behind should leave the user-facing pool automatically. Load balancing across replicas should account for cache warmth — round-robin spreads working set across all replicas, while consistent hashing of query keys can improve per-replica cache hit rates.

**Lag-aware patterns.** Session stickiness after writes, LSN-token waits, and "read from leader if the data was written in the last N seconds" are the standard correctness tools. Alternatively, design reads to be lag-tolerant: feeds, search results, recommendations, and analytics rarely need the freshest milliseconds. The failure to classify reads by freshness need is what produces "I posted and it disappeared" bugs.

**Replica purposes beyond reads.** Dedicated replicas for analytics (isolating heavy queries from OLTP), for backups (snapshot without loading the leader), for cross-region read locality (users read from a nearby region, accepting larger lag), and as failover candidates. Each purpose argues for different sizing and lag tolerance; an analytics replica running 20-minute queries will lag and must not silently join the user read pool.

**When replicas stop helping.** Write-bound systems (leader saturated by writes), read workloads dominated by a few hot rows that a cache would serve better, queries needing strong consistency, and working sets so large that every replica needs leader-sized storage anyway (replicas do not shard data — each holds everything). At that point the levers are caching, partitioning/sharding, or a different store for the hot path.

## Worked example (hypothetical)

Hypothetical: a content platform, 40,000 reads/sec and 1,500 writes/sec against Postgres. One leader handles writes plus ~8,000 reads/sec before CPU saturates. Add four replicas: each absorbs ~9,000 reads/sec after apply overhead, total read capacity ~36,000 plus leader headroom — enough, with lag typically under 300 ms. Article pages and feeds read from replicas; the author's own just-published article reads from the leader for 10 seconds post-publish (read-your-writes); payment and account pages always read from the leader. A fifth replica in another region serves local readers there with 1–2 seconds lag, acceptable for articles. Cost check: five full copies of a 2 TB database = 10 TB storage plus replication bandwidth of the write stream to five destinations. If writes grow to 15,000/sec and saturate the leader, replicas no longer help — the conversation becomes partitioning the write path.

## Comparisons & trade-offs

| Lever | Scales reads | Scales writes | Freshness | Complexity |
|---|---|---|---|---|
| Read replicas | Linearly-ish with k | No | Lag on replica reads | Routing, lag handling |
| Cache (Redis/local) | Massively for hot keys | No (can absorb) | TTL staleness | Invalidation |
| Vertical scaling | Some | Some | Strong | Cost ceiling |
| Sharding | Yes | Yes | Strong per shard | Cross-shard queries, rebalancing |
| CDN | Static/edge reads | No | TTL staleness | Cache key design |

## Failure modes & traps

- **Replica lag routed into user reads** without freshness classification — disappearing posts, stale balances.
- **Analytics queries on user-facing replicas** inflating lag and evicting cache for everyone.
- **Connection storms:** app fleet x pool size x replicas overwhelming connection limits; pool per replica and cap totals.
- **Replica as silent single point for a region** with no health-based removal from the pool.
- **Assuming replicas reduce leader load from writes:** replication shipping adds leader work; write-bound leaders get worse, not better.
- **Failover amnesia:** promoting a replica changes which node is leader; routing config and connection strings must follow automatically.

## Interview follow-ups

**Q: When do read replicas stop helping?** A: When writes saturate the leader, when reads need strong freshness, or when a cache serves the hot set better; replicas scale reads only, each holding full data.

**Q: How do you route reads safely?** A: Classify by freshness: writes and read-your-writes to leader, tolerant reads to lag-checked replicas, with automatic removal of lagging/unhealthy replicas.

**Q: Replica vs cache for read scaling?** A: Cache wins for hot-key, high-repeat reads and cuts latency most; replicas serve arbitrary queries over full data with SQL flexibility but lag.

**Q: Why dedicate an analytics replica?** A: Heavy scans would evict cache and inflate lag on user-facing replicas; isolation protects OLTP latency, accepting large lag on the analytics copy.

**Q: How many replicas is too many?** A: When replication shipping load, connection management, and full-copy storage costs outweigh read gains — diminishing returns typically after a handful per leader.

## Cheat sheet

- Replicas scale reads, never writes; each holds the full dataset.
- Classify reads by freshness; leader for read-your-writes, replicas for tolerant reads.
- Remove lagging replicas from the pool automatically.
- Write-bound → cache the hot path, shard, or change store; more replicas will not save you.

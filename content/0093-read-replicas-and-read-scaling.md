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

## Deep dive — derivations, edge cases and decision rules

Replica read capacity is not simply $k$ times one node, because each replica spends part of its budget replaying writes and because cache behaviour changes as you add nodes. Model one replica's total operation budget as $C$ ops/s, of which replay consumes $\alpha W$ where $W$ is the write rate and $\alpha > 1$ accounts for index maintenance and WAL decoding being more expensive per write than the original execution. Usable read capacity per replica is then $C - \alpha W$, and $k$ replicas deliver $k(C - \alpha W)$ — but only until the leader's cost of shipping WAL to $k$ destinations, roughly $k$ times the WAL byte rate in network egress plus per-connection overhead, becomes the binding constraint. Cache memory does not divide by $k$ either: every replica holds all data and must keep the same hot subset warm. Queueing sets the latency side: at utilisation $\rho$ per replica, mean response time inflates by about $1/(1-\rho)$ over service time, so running replicas at 90% CPU to "use the hardware" multiplies queueing delay roughly tenfold; the practical capacity of a replica is its throughput at $\rho \approx 0.6$–$0.7$, not its saturation throughput.

$$R_{total} = k\,(C - \alpha W), \qquad \text{latency inflation} \approx \frac{1}{1-\rho}$$

**Second worked example (hypothetical).** Consider a job-board API, unlike the content platform above: 60,000 reads/s and 4,000 writes/s at peak, one node budget $C = 25{,}000$ ops/s, replay cost factor $\alpha = 1.5$. Each replica spends $1.5 \times 4000 = 6{,}000$ ops/s replaying, leaving 19,000 for reads at saturation and about $0.65 \times 19{,}000 \approx 12{,}400$ at a sane utilisation target. Serving 60,000 reads/s therefore needs $\lceil 60000/12400 \rceil = 5$ replicas, not the 3 a naive $60000/25000$ suggests. Sensitivity: if writes double to 8,000/s while reads stay flat, replay consumes 12,000 ops/s per replica, usable reads fall to about 8,500 each, and you now need 8 replicas — write growth silently eats read capacity on every replica simultaneously, which is why replica count must be revisited when write rate changes, not only when reads grow. A cache changes the picture more than another replica: if 70% of reads are job-detail pages cacheable with a 60 s TTL, database reads drop to 18,000/s and 2 replicas suffice, at the cost of bounded staleness.

**Edge cases and failure analysis.** Replica promotion during failover shrinks read capacity at the worst moment: one replica becomes the leader, the read pool loses a member, and clients retrying against a reconnecting endpoint can stampede the survivors — capacity-plan for $k-1$ replicas serving peak, not $k$. A lagging replica removed from the pool concentrates its share of reads on the rest, potentially pushing them past $\rho = 0.9$ and cascading; load-shedding or a cache tier must absorb the step change. Connection arithmetic bites quietly: 200 app instances with a pool of 20 per replica across 5 replicas is 20,000 connections, each costing memory and scheduler overhead on the database; a proxy or smaller pools are mandatory at that scale. Read replicas also do not help reads that must see uncommitted or just-committed state, reads inside write transactions, or `SELECT ... FOR UPDATE` — code that opens a transaction and reads-then-writes must stay on the leader, and ORMs that silently route all reads to replicas break exactly this pattern. A distant replica adds RTT to every query: 50 ORM queries per page at 30 ms RTT adds 1.5 s unless batched.

**Decision rules.** Add replicas while reads:writes is at least roughly 5:1, lag tolerance exceeds typical lag by an order of magnitude, and per-replica utilisation at peak stays under about 70% with one replica assumed down. Prefer a cache first when the top 1% of keys attract over half of reads or when read latency, not throughput, is the complaint. Stop adding replicas and shard or re-architect when write replay consumes more than about a third of each replica's budget ($\alpha W > C/3$), when $k$ exceeds roughly 5–8 per leader and WAL shipping/connection management dominate, or when the leader itself saturates on writes. Evict replicas above about 2 s lag from user reads, and re-derive replica count whenever write rate moves by over 50%.

### Sources

- [Amazon RDS User Guide: Working with Read Replicas](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/USER_ReadRepl.html)
- [PostgreSQL documentation: High Availability, Load Balancing, and Replication](https://www.postgresql.org/docs/current/high-availability.html)

## Cheat sheet

- Replicas scale reads, never writes; each holds the full dataset.
- Classify reads by freshness; leader for read-your-writes, replicas for tolerant reads.
- Remove lagging replicas from the pool automatically.
- Write-bound → cache the hot path, shard, or change store; more replicas will not save you.

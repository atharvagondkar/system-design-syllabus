---
title: Sharding strategies: range, hash, directory-based
group: 5 · Databases
order: 94
---
# Sharding strategies: range, hash, directory-based

> 5.2 Replication & partitioning · Priority P0
## Definition

Sharding splits a dataset horizontally across multiple database nodes (shards), each holding a disjoint subset of rows, so storage and write throughput scale by adding nodes. The three classic strategies differ in how a key maps to a shard: range-based (contiguous key ranges per shard), hash-based (hash of the shard key modulo/virtual buckets), and directory-based (an explicit lookup table mapping key or tenant to shard). The shard key choice is among the most consequential decisions in a design because it determines load balance, which queries stay single-shard, and how painful future rebalancing will be.

## Intuition

A library that outgrows one building splits its collection. Range sharding shelves by surname ranges: finding all authors from M to P is one building, but a popular letter overloads its building. Hash sharding assigns each book by a scrambled code: load spreads evenly, but finding everything by one author means checking every building. Directory sharding keeps a master catalogue saying which building holds what: flexible — a celebrity author's collection can get its own building — but the catalogue itself becomes critical infrastructure every lookup depends on. Every sharding conversation is choosing which of those pains you prefer.

## Diagram

```text
Range:      shard by key range [a-f][g-m][n-z]  (scans easy, hot range)
Hash:       shard = hash(key) mod N            (even, scans scatter)
Directory:  lookup table key -> shard          (flexible, extra hop)
Shard key choice = load distribution + query locality decision.
```

## How it works

**Range-based.** Shard boundaries on key ranges (user IDs 0–1M, timestamps by month, alphabetical). Strengths: range scans and ordered queries stay within few shards; splitting a hot range is conceptually simple. Weaknesses: skewed access concentrates load (newest timestamp range takes all writes — the classic time-series hot shard), and range boundaries need active management as data grows unevenly.

**Hash-based.** `shard = hash(key) mod N`, or better, hash to a large fixed number of virtual buckets (e.g. 1,024) assigned to physical shards, so rebalancing moves buckets rather than rehashing everything. Consistent hashing is the ring variant minimising movement when nodes join/leave. Strengths: even spread for high-cardinality keys. Weaknesses: range queries scatter to all shards; related rows (a user's orders) co-locate only if they share the shard key.

**Directory-based.** A lookup service/table maps tenant/customer/key-range to shard, cached aggressively by clients. Strengths: per-tenant placement, easy migration of one tenant, isolation for large customers. Weaknesses: directory availability and lookup latency on the critical path, and the directory itself needs replication/caching to avoid becoming the bottleneck it was meant to remove.

**Choosing the shard key.** Criteria, in order: (1) present in the dominant queries, so they route to one shard; (2) high cardinality and even distribution under real access skew, not just uniform IDs; (3) co-locates data accessed together (orders with their items under customer_id); (4) stable — rows rarely change shard key, since moving rows between shards is expensive; (5) growth-aware — tomorrow's hot tenant should not land entirely on one shard. Composite keys (tenant_id + entity_id) and salting hot keys are refinements when one dimension is skewed.

```
routing examples:
  range:     shard = range_table.lookup(key)          # ordered, skew-prone
  hash:      shard = buckets[hash(key) % 1024]        # even, scatter for ranges
  directory: shard = directory.get(tenant_id)          # flexible, lookup dependency
single-shard query: shard key present with equality -> 1 node
scatter-gather:     no shard key -> all nodes, merge results
```

**What sharding costs.** Cross-shard joins, transactions, unique constraints, and secondary indexes all become application problems or scatter-gather operations. Schema changes and backups multiply by shard count. Rebalancing moves data under live traffic. These costs are why sharding is a later lever: exhaust indexing, caching, replicas, partitioning within one node, and vertical scaling first, and shard when write volume or data size genuinely exceeds one node.

## Worked example (hypothetical)

Hypothetical: a messaging app, 800 million messages/day (~9,300 writes/sec average, 30,000 peak), each message ~500 bytes, retained 2 years: ~290 TB total. One node cannot hold or write that. Shard by conversation_id hash into 1,024 virtual buckets across, initially, 32 shards: each shard takes ~1,000 writes/sec peak and ~9 TB. Fetching a conversation's history — the dominant query — routes to one shard and reads in order if messages cluster by (conversation_id, timestamp) within the shard. A celebrity group conversation with millions of members is the hot-partition risk: mitigate by capping group size, or sub-sharding mega-conversations by time bucket. Search across conversations does not run on shards at all; it goes to a separate search index fed by CDC. Notice the design states the dominant query, the key that makes it single-shard, the hot-spot mitigation, and where non-shard-friendly queries go.

## Comparisons & trade-offs

| Strategy | Load balance | Range scans | Rebalancing | Main risk |
|---|---|---|---|---|
| Range | Skew-prone | Single/few shards | Split ranges | Hot range (e.g. latest time) |
| Hash (+vbuckets) | Even for good keys | Scatter-gather | Move buckets | No locality for ranges |
| Consistent hashing | Even, minimal movement | Scatter-gather | ~1/N keys move | Hot keys still hot |
| Directory | Controllable per tenant | Depends on mapping | Remap entries | Directory availability/latency |

## Failure modes & traps

- **Shard key absent from main queries:** every request scatter-gathers; you built a slow distributed database with none of the benefits.
- **Low-cardinality or skewed key** (country, status, date) creating hot shards while others idle.
- **Time-based shard key for writes:** all current writes hit the newest shard — the textbook self-inflicted hot spot.
- **Too few shards initially** with no virtual-bucket layer, making growth a full rehash migration.
- **Cross-shard transactions assumed:** uniqueness and atomicity across shards need explicit design, not hope.
- **Sharding too early:** paying distributed-systems costs for load one well-tuned node handled.

## Interview follow-ups

**Q: How do you pick a shard key?** A: Start from dominant queries (key must route them to one shard), then check cardinality/skew under real access, co-location of related data, and key stability.

**Q: Range vs hash sharding?** A: Range preserves ordered/range access but risks hot ranges; hash spreads load evenly but scatters range queries. Virtual buckets soften hash rebalancing.

**Q: When is directory-based right?** A: Multi-tenant systems needing per-tenant placement/migration and isolation, accepting a cached, highly available lookup on the path.

**Q: What breaks when you shard?** A: Cross-shard joins, transactions, global uniqueness, and secondary indexes; each needs an application-level answer or a separate system.

**Q: How do you grow shard count?** A: Pre-partition into many virtual buckets and reassign buckets to new nodes with online data movement, rather than rehashing modulo N.

## Deep dive — derivations, edge cases and decision rules

The three strategies differ in the mathematics of load distribution. Hash sharding into $N$ shards assigns each key independently, so if there are $M$ roughly equal-traffic keys, the load per shard is binomial with mean $M/N$ and standard deviation $\sqrt{M/N \cdot (1 - 1/N)}$, giving a coefficient of variation near $\sqrt{N/M}$. With $M = 10^7$ keys and $N = 64$ shards that is about 0.25% — essentially perfect balance — but the derivation assumes keys carry equal traffic. Under Zipf-like popularity, where the $i$-th hottest key draws traffic proportional to $1/i^s$, balance is governed by where the top few keys land, and no hash function fixes a single key that alone exceeds one shard's capacity. Range sharding has the opposite profile: load per shard is whatever the access distribution over the key range says it is, so balance must be engineered by choosing boundaries at quantiles of *traffic*, not of key count, and re-derived as traffic shifts. Directory sharding replaces both with a cached lookup; balance is as good as recorded placement, and directory availability becomes critical, requiring replication and client caching.

$$\text{hash load CV} \approx \sqrt{\frac{N}{M}}, \qquad \text{range load} = \int_{\text{range}} f_{traffic}(x)\,dx$$

**Second worked example (hypothetical).** Take a multi-tenant invoicing SaaS, distinct from the messaging case: 20,000 tenants, the largest 50 generating 45% of 6,000 writes/s, total data 12 TB and growing 30%/year. Hash by tenant_id into 16 shards spreads the 19,950 small tenants evenly but places each giant tenant wholly on one shard; if the single largest tenant is 8% of writes (480/s) and a shard sustains 800 writes/s, that shard runs hot while others idle, and adding shards does not split the giant. Range sharding by tenant signup date is worse: new tenants write most, so the newest range absorbs a disproportionate share. Directory-based placement fits the actual distribution: pin each of the top 50 tenants to dedicated or lightly shared shards, hash the long tail across the rest, and migrate a tenant when it crosses a size threshold. Sensitivity: if instead the top tenant were only 0.5% of traffic, plain hash sharding would balance within a few percent and the directory's operational cost would buy nothing; the decision flips on measured skew, specifically the ratio of largest-tenant load to per-shard capacity. Hashing (tenant_id, invoice_id) would spread the giant but scatter-gather its invoice list, so tenant locality dominates.

**Edge cases and failure analysis.** Hash sharding with `hash(key) mod N` and no bucket layer makes growth from $N$ to $N+1$ remap about $N/(N+1)$ of keys, turning a capacity addition into a near-total data migration. Range sharding on auto-increment IDs concentrates all inserts on the last shard while older shards serve only reads — sometimes deliberately exploited for append-mostly data, usually an accident. Directory mappings cached by clients go stale during tenant migration, so routing must tolerate a "moved, retry at shard X" response rather than failing or, worse, writing to both homes. Shard keys that can change — a user switching tenant, an email used as key being edited — force row migration with dual-write windows; immutable surrogate IDs avoid the entire class.

**Decision rules.** Choose hash (with virtual buckets, at least roughly 10–50 buckets per shard, e.g. 1,024 buckets for up to ~64 shards) when the key is high-cardinality, the largest single key is under about 10% of a shard's capacity, and dominant queries carry the key. Choose range when ordered scans over the key are a primary access pattern and you can staff boundary management, splitting ranges before any shard exceeds about 70% of disk or write budget. Choose directory when tenant skew is extreme (top tenant above ~25% of a shard, or top 1% of tenants above ~30% of load), when per-tenant isolation/migration is a product requirement, and you can run the directory as replicated, cached infrastructure. In all cases, verify the key against the top five queries by volume: if fewer than about 90% of requests can route to a single shard, the key is wrong regardless of balance. Pre-size bucket counts for at least 3–5x growth, because re-bucketing later is a full migration.

### Sources

- [MongoDB Manual: Sharding](https://www.mongodb.com/docs/manual/sharding/)
- [Vitess documentation](https://vitess.io/docs/)

## Cheat sheet

- Shard key from dominant queries first, distribution second, stability always.
- Range = locality + hot spots; hash = balance + scatter; directory = flexibility + lookup dependency.
- Virtual buckets/consistent hashing make rebalancing survivable.
- Shard late: cache, replicas, partitioning, vertical scaling first.

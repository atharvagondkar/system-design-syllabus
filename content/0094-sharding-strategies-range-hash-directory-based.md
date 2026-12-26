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

## Cheat sheet

- Shard key from dominant queries first, distribution second, stability always.
- Range = locality + hot spots; hash = balance + scatter; directory = flexibility + lookup dependency.
- Virtual buckets/consistent hashing make rebalancing survivable.
- Shard late: cache, replicas, partitioning, vertical scaling first.

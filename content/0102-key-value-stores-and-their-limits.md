---
title: Key–value stores and their limits
group: 5 · Databases
order: 102
---
# Key–value stores and their limits

> 5.3 Database types & specialised stores · Priority P1
## Definition

A key–value store maps opaque keys to opaque values with get/put/delete semantics and, typically, no query capability beyond the key itself. Redis, Memcached, DynamoDB in simple mode, etcd, and embedded engines like RocksDB/LevelDB all occupy this space at different points of durability and distribution. The model's power is its narrowness: with only point lookups to support, implementations achieve extreme throughput, predictable latency, and simple scaling by key partitioning. Its limit is the same narrowness — any question not phrased as "value for this exact key" must be answered by the application, a secondary index you maintain, or another system.

## Intuition

A key–value store is a coat-check: hand over a ticket (key), get exactly your coat (value). It does not know what a coat is, cannot find "all red coats", and does not care. That ignorance is why it is fast and scalable — and why every feature beyond coat-check (search, filtering, aggregation, relationships) must be built in the layers around it, usually by encoding answers into keys at write time. Designing with key–value stores is largely key design: choosing keys so that the questions you will ask become exact lookups or short prefix scans.

## Diagram

```text
Client --GET/PUT/DELETE key--> KV store (opaque value)
  No secondary query: access pattern must be known by key design
  Conditional writes (CAS / SET NX), TTLs, ordered scans in some engines
Range: volatile cache (Memcached) to Raft-linearizable (etcd).
```

## How it works

**Core operations and guarantees.** `GET`, `PUT`/`SET`, `DELETE`, often compare-and-swap or conditional writes (`SET NX`, version checks), TTL expiry, and sometimes range/prefix scans if keys are ordered (RocksDB, etcd, DynamoDB sort keys). Consistency ranges from eventual (distributed caches) to linearizable (etcd via Raft, single-node Redis by serial execution). Durability ranges from none (Memcached) to WAL-backed (RocksDB, Redis AOF). Naming where a given store sits on those two axes matters more than the family label.

**Key design as schema.** Because queries are key-shaped, structure is encoded in keys:

```
session:{session_id}            -> session blob, TTL 30m
user:{id}:profile               -> profile JSON
user:{id}:cart                  -> cart JSON
ratelimit:{user_id}:{minute}    -> counter, TTL 120s
feature:{flag}:{user_id}        -> "on"/"off" (or hash locally)
```

Prefix conventions enable scans/debugging in ordered stores and keyspace notifications; hash-tag conventions (`{user:42}:cart`) co-locate related keys on one cluster slot when multi-key operations need atomicity.

**Scaling.** Partition by key hash across nodes (consistent hashing, slots, ranges); each partition is independent, so throughput scales near-linearly for uniform key access. Replication per partition provides availability. The failure mode is always key skew: one hot key cannot be split by adding nodes, only by splitting the key itself (salting) or caching/replicating its value.

**What applications build on top.** Sessions, caches, feature flags, rate-limit counters, idempotency keys, distributed locks (with fencing caveats), shopping carts, leaderboards (sorted sets where supported), and materialised views keyed for exact reads. Secondary access paths mean maintaining additional key mappings at write time (`email:{email} -> user_id`), with the consistency burden that implies — the mapping and the primary record can diverge without transactions or reconciliation.

**Value size and shape.** Values are blobs: serialised JSON/protobuf, often compressed. Large values (megabytes) hurt network, memory, and replication; store large payloads in object storage and keep pointers in the KV store. Partial updates require read-modify-write of the whole value unless the store offers typed structures (Redis hashes) — a real cost for large, frequently-patched objects.

## Worked example (hypothetical)

Hypothetical: an API platform needs rate limiting at 50,000 requests/sec across 200 API keys, limit 1,000 requests/minute/key. Design: Redis counters keyed `rl:{api_key}:{minute_epoch}` with atomic `INCR` and TTL set on first increment; each request does one increment (~0.3 ms) and compares to the limit. Memory: 200 keys x small integers — trivial; the hot-key concern is per-key request rate (a single API key at 20,000 req/sec concentrates on one Redis slot/thread), mitigated by local token-bucket pre-filtering in each gateway instance syncing periodically, accepting approximate limits. Contrast with a relational counter table: 50,000 row updates/sec on 200 hot rows serialises on row locks and bloats WAL — the KV store wins because the access pattern is exactly its shape. If product then asks "show usage by endpoint by hour for billing", that is not a KV query; emit usage events to a stream/warehouse and aggregate there.

## Comparisons & trade-offs

| Dimension | Key–value | Document | Relational |
|---|---|---|---|
| Query | Exact key (+ prefix scan if ordered) | Field filters, indexes | Full SQL, joins |
| Schema | In key naming + value blob | Flexible documents | Enforced tables |
| Scaling | Partition by key, near-linear | Sharding | Vertical, then sharding |
| Atomicity | Single key (CAS/multi-key if co-located) | Single document | Multi-row ACID |
| Latency | Sub-ms to few ms | Few ms | ms, query-dependent |
| Best fit | Cache, session, counters, flags | Aggregates | Invariants, ad-hoc queries |

## Failure modes & traps

- **Building queries the store cannot answer,** then scanning the keyspace in production (`KEYS *` on Redis blocks the server).
- **Hot keys** concentrating traffic on one node/slot with no salting or local pre-aggregation.
- **Secondary mappings drifting** from primary records without reconciliation.
- **Giant values** rewritten wholesale for tiny updates; split fields or use typed structures.
- **Treating a cache-grade store as durable** (no persistence/replication) for data that must survive.
- **No TTL discipline:** session/idempotency keys accumulating forever until memory pressure evicts live data.

## Interview follow-ups

**Q: When is key–value the right store?** A: Access is exact-key by nature — sessions, caches, counters, flags, idempotency — and scale/latency matter more than query flexibility.

**Q: How do you query by a secondary attribute?** A: Maintain a mapping key at write time (with reconciliation), or use a store with secondary indexes; accept the consistency cost explicitly.

**Q: How does it scale, and what breaks first?** A: Partition by key hash for near-linear throughput; hot keys break first because one key lives on one node.

**Q: Consistency/durability range in this family?** A: From volatile eventual caches to Raft-linearizable etcd and WAL-durable RocksDB; name the specific store's guarantees, not the family's.

**Q: Large values?** A: Keep blobs in object storage, pointers in KV; large values punish memory, replication, and read-modify-write updates.

## Deep dive — derivations, edge cases and decision rules

### Mechanism: why point lookups are cheap and everything else is not

A hash-table-backed key–value store resolves a key in expected $O(1)$ probes, independent of total key count $N$, provided load factor $\alpha = N / \text{buckets}$ stays bounded; probe length grows as roughly $1/(1-\alpha)$, so at $\alpha=0.9$ expected probes are about ten times those at $\alpha=0.5$, which is why engines rehash or use extendible hashing long before the table fills. Ordered stores (RocksDB, etcd's B-tree) pay $O(\log N)$ comparisons but buy prefix scans. The real cost driver is usually not lookup but value movement: throughput in bytes is bounded by $\text{ops/sec} \times (\text{key}+\text{value size})$, so doubling value size at fixed network bandwidth halves sustainable operations. Memory per entry is similarly dominated by overhead for small values: a 50-byte value in a store with 90 bytes of key, pointer, expiry and allocator overhead costs about $2.8\times$ its payload, and that multiplier, not raw payload, sizes the fleet.

$$
\text{bytes/sec} \approx \text{ops/sec}\times (k+v),\qquad E[\text{probes}] \sim \frac{1}{1-\alpha},\qquad \text{RAM} \approx N\,(k+v+\text{overhead})
$$

### Second worked example (hypothetical): session store sizing and sensitivity

Hypothetical: a consumer app holds 80 million active sessions, each a 400-byte JSON blob under a 36-byte key, read 120,000 times/sec and written 15,000 times/sec. Payload memory is $80\text{M}\times 436 \approx 35$ GB, but with roughly 100 bytes/entry overhead and allocator fragmentation factor $1.3$, one copy needs about $80\text{M}\times 536\times 1.3 \approx 56$ GB; with one replica for failover, budget $\approx 112$ GB of RAM across the cluster. Network egress for reads is $120{,}000\times 436 \approx 52$ MB/sec — trivial — so RAM, not bandwidth, is the constraint. Sensitivity: if product adds a 2 KB "recent activity" field to every session, value size grows $6\times$, one copy balloons past 250 GB, and read egress to $\approx 290$ MB/sec, while the access pattern (fetch whole session) rarely needs that field. The fix is structural, not more nodes: split the hot 400-byte core from the cold activity blob under a second key fetched only on profile screens, or move activity to the primary database. The same arithmetic in reverse justifies the store: 135,000 point operations/sec is far beyond comfortable row-lock territory for a relational table, yet routine here.

### Edge cases and failure analysis

Expiry is not free: mass simultaneous TTL expiry (for example, sessions all created during a launch spike with identical 30-day TTLs) concentrates deletion work and can stall a single-threaded engine; jitter TTLs by $\pm 10\%$. Compare-and-swap loops under contention degrade into retry storms — if 100 writers CAS the same key, about 99 fail each round, so effective throughput collapses roughly as $1/\text{contenders}$. Distributed locks built on `SET NX` with a TTL are unsafe for correctness unless the protected resource checks a fencing token, because a paused lock holder can wake after expiry and write over its successor. Eviction policies interact badly with mixed workloads: an `allkeys-lru` cache will happily evict rate-limit counters to make room for cache entries, silently disabling protection. Finally, keyspace scans and big-key deletions are $O(\text{size})$ blocking operations in single-threaded engines; one 5-million-member set deleted synchronously can freeze the node for seconds.

### Decision rules and thresholds

Choose key–value when at least roughly 95% of accesses are exact-key and values stay under about 10 KB; beyond that, split values or use a document/relational store. Keep per-entry overhead in the sizing model whenever values are under 1 KB, and provision RAM at $1.5$–$2\times$ computed payload per copy. If a single key exceeds roughly 10–20% of one node's throughput, salt it into $S$ sub-keys and aggregate on read, accepting $S\times$ read cost. Require fencing tokens for any lock guarding correctness, jitter all bulk TTLs, and separate evictable cache data from non-evictable counters into different instances or policies.

### Sources

- [Redis documentation](https://redis.io/docs/latest/)
- [etcd documentation](https://etcd.io/docs/)

## Cheat sheet

- Get/put/delete by exact key; key design is the schema.
- Scales by key partitioning; hot keys are the ceiling.
- Secondary access = maintained mappings + reconciliation, or another system.
- Pin down durability/consistency per store; family label guarantees neither.

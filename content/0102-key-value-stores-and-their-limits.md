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

## Cheat sheet

- Get/put/delete by exact key; key design is the schema.
- Scales by key partitioning; hot keys are the ceiling.
- Secondary access = maintained mappings + reconciliation, or another system.
- Pin down durability/consistency per store; family label guarantees neither.

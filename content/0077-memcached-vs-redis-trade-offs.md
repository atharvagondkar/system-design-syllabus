---
title: Memcached vs Redis trade-offs
group: 4 · Caching
order: 77
---
# Memcached vs Redis trade-offs

> 4.2 Cache failure modes & Redis · Priority P1
## Definition

Memcached and Redis are both in-memory key–value caches reached over the network, but they optimise for different jobs. Memcached stores opaque byte blobs under a key, with a TTL and an optional CAS token, and nothing else: no data structures, no persistence, no replication built in. Redis stores typed values — strings, hashes, lists, sets, sorted sets, streams, bitmaps, HyperLogLogs — and executes operations on them server-side, with optional RDB/AOF persistence, replication, and clustering. Choosing between them is therefore not mainly a speed contest; it is a decision about whether the cache is a dumb, disposable blob store or a data-structure server that happens to live in RAM.

## Intuition

Picture Memcached as a warehouse of sealed boxes: you put a box in, you take the whole box out, and the warehouse never looks inside. Redis is a workshop bench: the material stays on the bench and you ask the bench to increment a counter, pop from a list, or rank members in a sorted set without hauling everything back to your application. If your access pattern is "fetch this rendered page / serialised object whole", the sealed box is enough and its simplicity is a feature. If your pattern is "update one field of a hash", "keep the top 100 scores", or "expire this session but read its fields selectively", shipping whole blobs back and forth wastes bandwidth and creates read-modify-write races that server-side operations avoid.

## Diagram

```text
Memcached: multi-threaded, opaque blobs, client-side hashing,
           no persistence/replication; dead node = cache misses
Redis:     typed structures, atomic ops, RDB/AOF, replicas/Cluster;
           command execution largely single-threaded per node
Blob cache at huge scale vs shared data-structure toolbox.
```

## How it works

**Threading model.** Memcached is multi-threaded: worker threads handle connections in parallel, so one node can saturate many cores and very high request rates for simple GET/SET of small values. Classic Redis executes commands on a single main thread (with I/O threads in newer versions for socket work), which makes every command atomic without locks but caps single-node throughput at roughly one core's worth of command execution — commonly on the order of 100k+ simple ops/sec, workload-dependent. That single-threaded atomicity is exactly why `INCR`, `LPUSH`+`LTRIM`, and Lua scripts are safe building blocks.

**Memory management.** Memcached allocates memory in slab classes: fixed-size chunks grouped by size class, LRU eviction within a class. This avoids fragmentation for uniform values but wastes space when value sizes straddle classes, and a hot slab class can evict while other classes sit idle. Redis uses a general allocator (jemalloc) and offers eviction policies such as `allkeys-lru`, `volatile-ttl`, and approximated LFU, plus per-key expiry.

**Scaling and failure.** Memcached has no built-in replication or sharding; clients (or a proxy such as mcrouter) consistent-hash keys across nodes, and a dead node simply means its keys miss and refill from the database. Redis offers primary–replica replication, Sentinel failover, and Redis Cluster with 16,384 hash slots. That buys availability and data-structure operations across a cluster, at the cost of operating failover, slot migration, and multi-key restrictions (keys in one command must share a hash slot, via hash tags like `{user:42}:cart`).

**Persistence.** Memcached data is gone on restart — acceptable when it is purely a cache in front of a database. Redis can snapshot (RDB) or append every write (AOF, with `appendfsync everysec` losing at most about a second), which lets it serve as a primary store for sessions, queues, or rate-limit counters where total loss would hurt.

```
cache-aside read (either system):
  v = GET key
  if v is null: v = DB.query(); SET key v TTL=300+jitter
  return v

Redis-only atomic counter with window:
  n = INCR rl:{user:42}:2026-12-26T09
  if n == 1: EXPIRE rl:{user:42}:2026-12-26T09 3600
  allow = n <= 1000
```

## Worked example (hypothetical)

Suppose a product page receives 40,000 reads/sec, each rendering a 20 KB serialised blob, and a leaderboard sidebar needs the top 50 sellers updated on every order (200 orders/sec). Hypothetical sizing: the page cache is pure blob fetch, so Memcached nodes with 64 GB RAM each, client-side consistent hashing, and a 120-second TTL absorb it; a node loss causes a refill spike of roughly 1/N of keys, softened by request coalescing. The leaderboard, by contrast, belongs in a Redis sorted set: `ZINCRBY board 1 seller_id` per order and `ZREVRANGE board 0 49 WITHSCORES` per render. Doing that in Memcached would mean read-modify-write of the whole board blob 200 times/sec with lost updates under concurrency. Many real systems run both, or standardise on Redis and accept operating it.

## Comparisons & trade-offs

| Dimension | Memcached | Redis |
|---|---|---|
| Value model | Opaque blobs, ≤1 MB default item limit | Typed structures, up to 512 MB per value |
| Threading | Multi-threaded workers | Single main thread, atomic commands |
| Persistence | None | RDB snapshots, AOF log |
| Replication/cluster | Client-side hashing only | Replicas, Sentinel, Cluster slots |
| Server-side logic | CAS only | Lua scripts, transactions (MULTI/EXEC) |
| Best fit | Huge simple blob cache | Counters, queues, rankings, sessions |

## Failure modes & traps

- **Treating Redis as a database by accident:** enabling persistence and then depending on it without testing restore time; a large RDB reload can take minutes while the node serves nothing.
- **Big-key and hot-key pain in Redis:** one 50 MB hash or a celebrity key concentrates load on one slot/thread; Memcached spreads blobs but cannot fix a single hot key either — replicate or split it.
- **Slab-class waste in Memcached:** mixed value sizes inflate memory use; measure slab stats before assuming you need more nodes.
- **Cache stampede after node loss:** either system needs TTL jitter, request coalescing, or stale-while-revalidate so thousands of misses do not hit the database simultaneously.
- **Assuming eviction equals expiry:** under memory pressure both systems evict live keys; correctness must never depend on a cached key still being present.

## Interview follow-ups

**Q: When would you still pick Memcached today?** A: Very large, simple, read-heavy blob caching where multi-threaded throughput per node and operational simplicity matter, the database is the source of truth, and no server-side structures are needed.

**Q: Why does Redis's single thread help correctness?** A: Each command runs to completion without interleaving, so increments, list pushes, and Lua scripts are atomic without distributed locks; the cost is a per-node CPU ceiling you scale past with Cluster sharding.

**Q: How do you scale Redis writes beyond one node?** A: Redis Cluster shards keys across 16,384 slots; design keys so hot data spreads, use hash tags only where multi-key atomicity is truly required, and accept that cross-slot transactions are unavailable.

**Q: What happens to each system when a node dies?** A: Memcached keys on that node miss and refill from the database, risking a thundering herd. Redis with replicas promotes a replica via Sentinel/Cluster, with a brief window of possible write loss if replication was asynchronous.

**Q: Can Redis replace your database for sessions?** A: Often yes, with AOF persistence, replicas, and memory headroom, because session loss is tolerable and access is by key; it is a poor fit for relational queries, joins, or data that must never be evicted.

## Deep dive — derivations, edge cases and decision rules

The core trade-off can be derived from where work happens per request. For an opaque blob of size $s$, both systems move $s$ bytes over the network per read, so throughput is bounded by bandwidth and per-request overhead; Memcached's multi-threaded workers parallelise that overhead across cores, giving higher simple-operation throughput per node. For a partial update to one field of a large object, the blob model must read, modify and rewrite all $s$ bytes and risks lost updates between concurrent writers, while a Redis hash updates one field in $O(1)$ server-side. The crossover is therefore about access shape, not raw speed: as the ratio of touched bytes to stored bytes falls, server-side structures win by roughly that ratio in bandwidth and by eliminating read-modify-write races. Memory efficiency differs similarly. Memcached slab classes quantise allocations, so expected internal waste depends on how value sizes distribute within classes; Redis pays per-key overhead plus allocator fragmentation but stores small structures compactly. Neither dominates universally — the value-size distribution decides.

$$\text{blob update cost} = O(s) \text{ bytes moved}, \qquad \text{field update cost} = O(1), \qquad \text{advantage} \approx \frac{s}{\text{bytes touched}}$$

Hypothetical second example: a session service stores 2 million sessions of 1.5 KB each, updated on roughly every request to refresh a last-seen timestamp, at 35,000 requests/s. As blobs, each update rewrites 1.5 KB, about 52 MB/s of write traffic plus read-modify-write races when parallel requests share a session. As Redis hashes, updating one field moves tens of bytes and is atomic. Sensitivity reverses for a contrasting workload: rendered article pages of 60 KB read 80,000 times/s and never partially updated move 4.8 GB/s either way, so bandwidth and multi-threaded blob serving dominate, and Memcached's simplicity plus lack of persistence is a virtue because the database remains the source of truth. A mixed estate is therefore rational: blobs where $s$ is fetched whole, structures where fields mutate. The mistake is forcing one system to serve both shapes and paying the wrong cost on each.

Edge cases hide in limits and failure semantics. Memcached's default 1 MB item limit silently rejects larger values unless reconfigured, so a growing serialised object can start failing writes while reads keep missing. Redis values can be far larger, which invites big-key pathologies that block the executor and saturate one node's network. Memcached node loss is a clean miss storm for its share of keys; Redis replica promotion preserves most data but introduces a window where acknowledged writes may vanish and clients must rediscover the topology. Eviction semantics differ under pressure: slab-class LRU can evict hot items in a contended size class while memory sits idle in other classes, whereas Redis approximated LFU evicts by sampled popularity across the keyspace. Operationally, Redis persistence creates an expectation of durability that must be engineered and tested; Memcached's total-loss-on-restart is at least impossible to misunderstand.

Decision rules: choose Memcached when values are fetched whole, exceed a few KB, change rarely, and total cache loss is merely a performance event — especially at very high read rates where per-node multi-threaded throughput reduces fleet size. Choose Redis when any of these hold: field-level updates, atomic counters or rate limits, rankings, queues with acknowledgements, pub/sub invalidation, or a requirement that restart not empty the store. Quantify before deciding: measure value-size distribution, read-to-write ratio, and touched-bytes ratio from production traces; if partial updates exceed roughly 10% of writes on objects larger than a few KB, structures usually win. Whichever is chosen, budget for TTL jitter, request coalescing and a cold-cache plan, because neither system protects the origin from a synchronised miss storm by itself.

### Sources

- [Memcached](https://memcached.org/)
- [Redis documentation](https://redis.io/docs/latest/)

## Cheat sheet

- Memcached: multi-threaded, slab allocator, blobs only, no persistence/replication, client-side hashing.
- Redis: typed structures, atomic single-threaded commands, RDB+AOF, replicas/Sentinel/Cluster (16,384 slots).
- Need counters/rankings/queues/pub-sub → Redis. Need max simple blob throughput with minimal ops → Memcached.
- Either way: TTL jitter, coalescing, never depend on a key surviving eviction.

---
title: Redis data structures for system design
group: 4 · Caching
order: 74
---

# Redis data structures for system design

## Definition

Redis is an in-memory data-structure server: beyond string key-value pairs it offers hashes, lists, sets, sorted sets, bitmaps, HyperLogLog, streams, and geospatial indexes, each with atomic operations executed server-side. For system design, the value is choosing the structure that makes the operation O(1) or O(log N) in one round-trip instead of shipping data to the application: sorted sets for leaderboards, streams for event logs with consumer groups, bitmaps for presence, HyperLogLog for approximate unique counts.

## Intuition

Redis is less a cache than a toolbox of shared, atomic data structures with network access. The design question shifts from 'where do I store this' to 'which structure makes my operation a single atomic step'. Counting unique visitors exactly needs a set per day; approximately needs 12 KB of HyperLogLog. A leaderboard maintained by application-side sorting is a race condition; a sorted set makes rank queries trivial and atomic.

## Diagram

```text
App --> Redis (atomic ops, one round trip)
  String: INCR counter        Hash: session fields
  Sorted set: ZINCRBY board   List/Stream: queue, event log
  Set: unique visitors        Bitmap/HLL: approx counts
  Lua/Functions: check-and-set atomically server-side
```

## How it works / Formal theory

Core structures and design uses: Strings (counters with INCR, cached blobs, distributed locks with SET NX PX); Hashes (objects with field-level updates, session data); Lists (queues with LPUSH/BRPOP, recent-activity feeds capped with LTRIM); Sets (unique members, set algebra SINTER/SUNION for mutual friends, tag indexes); Sorted sets (leaderboards ZADD/ZRANK/ZREVRANGE, priority queues, rate-limit sliding windows with timestamps as scores, delayed jobs); Bitmaps (daily active users per day as bits over user IDs, 1M users = 125 KB/day, BITOP for cohort intersections); HyperLogLog (unique counts with ~0.81% standard error in 12 KB regardless of cardinality); Streams (append-only log with consumer groups, pending-entry tracking, trimming — a lightweight Kafka for moderate scale); Geospatial (GEOADD/GEOSEARCH radius queries over sorted-set internals).

Atomicity and scripting: single commands are atomic; MULTI/EXEC transactions queue commands without rollback; Lua scripts (EVAL) and Redis Functions execute atomically server-side for check-and-set patterns like token-bucket rate limiting or lock release with ownership verification. In Cluster mode, multi-key operations require keys in the same hash slot — hash tags {user:123} force co-location. Complexity awareness matters: O(N) commands (KEYS, SMEMBERS on huge sets, SUNION of large sets) block the single-threaded executor and stall all clients; use SCAN, SSCAN, and bounded ranges instead.

Memory economics: Redis stores everything in RAM with per-key overhead (often tens of bytes plus value; encoding- and version-dependent — measure with `MEMORY USAGE`), so design includes key naming, TTLs on everything cache-like, and encoding awareness (small hashes/lists use compact listpack encoding; hash-max-listpack-entries thresholds). Eviction policy and maxmemory must be set deliberately. Persistence and replication make Redis usable beyond caching, but durability guarantees are weaker than a database's unless configured and replicated carefully.

```text
leaderboard: ZADD board score user; ZRANK/ZREVRANGE O(log N)
bitmap DAU: 1M users = 125KB/day; HyperLogLog: 12KB, ~0.81% error
sliding-window limit: ZADD timestamps, ZREMRANGEBYSCORE, ZCARD (Lua atomic)
```

```text
App ─▶ Redis: ZINCRBY leaderboard 10 user:42   (atomic, one round-trip)
App ─▶ Redis: SET lock NX PX 5000 / Lua release-if-owner
```

## Worked example

Hypothetical: a gaming platform needs a global leaderboard for 5 million players, updated 20,000 times/s, with rank queries at 50,000/s. A sorted set holds 5M members in roughly 400–500 MB RAM; ZINCRBY and ZRANK are O(log 5M) ≈ 23 steps, easily sustaining the rates on one node, though sharding by region is planned for headroom. Daily-active tracking uses bitmaps: 5M users = 625 KB per day, BITOP AND across 7 days computes weekly-retained cohorts in milliseconds. Unique visitors per campaign use HyperLogLog at 12 KB each instead of exact sets that would cost gigabytes. The same features in a relational DB would need indexes, aggregation queries, and careful concurrency control — the structure choice is the design.

## Comparisons & trade-offs

| Structure | Operations | System-design uses | Watch out |
|---|---|---|---|
| String | GET/SET/INCR, SET NX PX | Cache, counters, locks | Large values, hot keys |
| Hash | HSET/HGETALL field ops | Objects, sessions | Huge hashes, encoding thresholds |
| List | LPUSH/BRPOP, LTRIM | Queues, recent feeds | No consumer groups/acks |
| Set | SADD, SINTER/SUNION | Uniqueness, tag indexes, friends | O(N) algebra on big sets |
| Sorted set | ZADD/ZRANK/ZRANGEBYSCORE | Leaderboards, rate limits, delayed jobs | Memory per member |
| Bitmap/HyperLogLog | SETBIT/BITOP, PFADD/PFCOUNT | DAU cohorts, approx uniques | HLL error ~0.81%, no membership |
| Stream | XADD/XREADGROUP/XACK | Event log, job queues with acks | Trimming, pending management |
| Geo | GEOADD/GEOSEARCH | Nearby search | Precision, hot regions |

## Failure modes & traps

- Using Redis as a plain string cache while reimplementing leaderboards/queues in application code with races.
- O(N) commands (KEYS, SMEMBERS, HGETALL on giant structures) blocking the single-threaded executor for all clients.
- Multi-key transactions in Cluster mode without hash tags, failing with CROSSSLOT errors.
- No TTLs or maxmemory policy, so memory grows until OOM instead of evicting cache-like data.
- Treating Redis durability as database-grade without persistence/replication configuration to match.

## Interview follow-ups

**Q: Leaderboard at 100M players — still one sorted set?**

Memory (~8–10 GB) and single-node throughput become limits; shard by region/league, or use tiered designs (exact top-K plus approximate ranks). Sorted set remains the core primitive.

**Q: Streams vs lists for job queues?**

Streams give consumer groups, acknowledgements, pending-entry recovery, and replay; lists are simpler but lose jobs on consumer crash. Choose by delivery guarantee needed.

**Q: When is HyperLogLog acceptable?**

Analytics uniques where ~1% error is fine and memory matters. Not for billing, quotas, or membership tests.

**Q: How do you implement a safe distributed lock in Redis?**

SET key token NX PX ttl; release via Lua comparing token; use fencing tokens downstream. Understand Redlock debate and clock/pause assumptions for correctness-critical locks.

**Q: What blocks Redis and how do you avoid it?**

Big O(N) commands, huge values, fork during persistence, and slow Lua scripts. Use SCAN family, bound ranges, monitor slowlog and latency doctor.

## Cheat sheet

- Pick the structure that makes the operation atomic and O(1)/O(log N).
- Sorted sets: leaderboards, sliding-window limits, delayed jobs.
- Bitmaps for cohorts, HyperLogLog for approximate uniques (12 KB).
- Lua/Functions for atomic check-and-set; hash tags for cluster multi-key.
- Avoid O(N) commands; set TTLs, maxmemory, eviction deliberately.

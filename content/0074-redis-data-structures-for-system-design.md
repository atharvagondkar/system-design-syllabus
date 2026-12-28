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

## Deep dive — derivations, edge cases and decision rules

Each Redis structure is a bet on which operation must be atomic and what its complexity may depend on. Sorted sets maintain a hash table plus a skiplist, so membership is $O(1)$ while rank and range operations cost $O(\log N + M)$ for $M$ returned members; that is why fetching the top 50 stays cheap as membership grows, but returning 500,000 members is expensive regardless of $N$. HyperLogLog replaces exact counting with register maxima: with $2^p$ registers the relative standard error is about $1.04/\sqrt{2^p}$, and Redis's fixed configuration yields roughly 0.81% error in 12 KB, independent of cardinality — the derivation explains both the magic and the floor: error cannot be tuned down without more registers. Bitmaps trade the opposite way, costing exactly one bit per possible ID whether or not that user exists, so they win when ID space is dense and lose when IDs are sparse 64-bit values. Streams separate appending from consumption: consumer groups track a last-delivered ID plus a pending-entries list, giving at-least-once delivery whose redelivery cost depends on how promptly consumers acknowledge.

$$\sigma_{HLL} \approx \frac{1.04}{\sqrt{2^p}}, \qquad \text{bitmap bytes} = \frac{\text{ID space}}{8}, \qquad \text{sorted-set range} = O(\log N + M)$$

Hypothetical second example: a music service tracks listening streaks and a weekly chart. Exact daily listeners per artist as sets would cost, hypothetically, 40 bytes per member; an artist with 8 million daily listeners needs about 320 MB for one day, and a thousand such artists is untenable. HyperLogLog per artist per day costs 12 KB, so a thousand artists cost 12 MB, with counts accurate to about $\pm 0.81\%$ — fine for charts, wrong for royalty payouts. Sensitivity flips the choice at small scale: an indie artist with 500 listeners costs about 20 KB as an exact set, comparable to the HyperLogLog, while also answering membership questions the sketch cannot. The chart itself is a sorted set updated 30,000 times/s; each update is $O(\log N)$, trivial, but a naive full-chart export returning all members nightly is an $O(N)$ blocking operation that should be paged with range scans in batches.

Edge cases are mostly complexity and encoding cliffs. Small hashes and lists use compact listpack encoding until entry-count or value-size thresholds are crossed, after which memory per element jumps; a session hash that grows past the threshold can double its footprint overnight as fields are added. `HGETALL` on a hash with a million fields, `SMEMBERS` on a huge set, or a Lua script looping over a large structure blocks the single-threaded executor for every client, turning one structure choice into a fleet-wide latency incident. Sorted-set scores are double-precision floats, so integer counters above $2^{53}$ lose exactness and timestamps-as-scores need care with ties. Stream trimming by length can delete entries a slow consumer group has not yet read, silently breaking at-least-once expectations. Hash tags force co-location for multi-key atomicity but concentrate a whale tenant's structures onto one slot.

Decision rules: choose the structure by the atomic operation, not the storage shape — if the design needs rank, use a sorted set; membership plus algebra, a set; approximate cardinality only, HyperLogLog; dense-ID cohorts, bitmaps. Require any command returning unbounded results to be replaced by a bounded range or scan with batch sizes in the hundreds. Budget memory from measured per-element cost at production cardinality, and re-measure after encoding thresholds. Use Lua or Functions only for short check-and-set logic, keeping script runtime well under a millisecond. If a structure's single-key size would exceed roughly 100 MB or its update rate a quarter of node capacity, shard it by tenant, region or time bucket before launch rather than after the first hot-key incident.

### Sources

- [Redis documentation](https://redis.io/docs/latest/)
- [Redis commands](https://redis.io/commands/)

## Cheat sheet

- Pick the structure that makes the operation atomic and O(1)/O(log N).
- Sorted sets: leaderboards, sliding-window limits, delayed jobs.
- Bitmaps for cohorts, HyperLogLog for approximate uniques (12 KB).
- Lua/Functions for atomic check-and-set; hash tags for cluster multi-key.
- Avoid O(N) commands; set TTLs, maxmemory, eviction deliberately.

---
title: Real-time leaderboards and ranking
group: 9 · Real-time & geo
order: 187
---
# Real-time leaderboards and ranking

## Definition
A real-time leaderboard maintains players'/items' scores and serves top-N lists and individual rank queries with low latency as scores update continuously. The canonical structure is a sorted set (Redis ZSET: skiplist + hash) supporting score update and rank lookup in O(log N), with sharding, time-windowed boards, and approximate ranking as scale or scope grows.

## Intuition
"Where do I rank?" is the hard query: top 100 is easy to cache, but rank of an arbitrary user among 100 million, updated every second, needs an order-statistics structure. Sorted sets answer both from one structure. The design tension is scope — global vs friends vs regional vs weekly boards multiply the number of sets — and write rate when every game event updates scores.

## Diagram

```
[Score updates] --> [Redis sorted set: ZADD] --> [ZREVRANK / top-K]
                          |  shard by board/region when hot
                          v
                    [Durable scores DB: rebuild source]
```

## How it works / Formal theory
Redis ZADD updates a member's score O(log N); ZREVRANGE gets top N; ZREVRANK gets a member's rank O(log N); ZCOUNT counts members in a score range. Memory is roughly 100+ bytes per member in Redis, so 100M members is 10+ GB — shard by board (region/league) or accept a dedicated cluster. Score design encodes tie-breaking: composite scores pack primary score and tie-breaker (earlier achievement time ranks higher) into one float/integer carefully, since float64 has 53 bits of integer precision.

```
rank query: ZREVRANK board user        O(log N)
top-N:      ZREVRANGE board 0 99 WITHSCORES
around-me:  rank r -> ZREVRANGE board r-5 r+5
percentile: 1 - rank / ZCARD board
```

Time-windowed boards (daily/weekly) use separate keys per window with expiry, or sliding-window buckets summed on read. Friends leaderboards filter global scores to a friend set at read time (fetch friends' scores, sort in app) rather than maintaining per-user boards. Anti-cheat validation must precede score writes; leaderboard integrity is a product feature. Approximate rank via score histograms/buckets serves percentile displays when exact rank is unnecessary. Persistent storage of scores in a database with the sorted set as a rebuildable index protects against cache loss.

## Worked example
Hypothetical: a game with 30 million monthly players, scores updating 20k/sec at peak. One Redis sorted set of 30M members uses roughly 3–4 GB and handles 20k ZADD/sec plus rank queries easily on one node, with replicas for reads. Weekly board is a separate key expiring after 8 days; season board persists. Top-100 is cached at the API layer for 1 second during peak events. A player's profile shows global rank (ZREVRANK), percentile, and friends rank computed by fetching 200 friends' scores and sorting. Score packing: score = points × 10^7 + (10^7 − seconds_since_season_start mod 10^7) so earlier achievers win ties — checked against float64 precision at maximum points. On Redis failover, the board rebuilds from the scores table in the database.

Season resets and league promotion/relegation add batch jobs around the real-time core: snapshot final standings, award prizes from the persisted scores table, seed new boards. Designing reset as a key rotation — new board key, old key archived — avoids clearing a huge sorted set in place during peak play.

Read scaling for top-N during viral moments is a caching problem: the top 100 changes constantly but can be served a second stale to millions of viewers. Cache at the API/CDN layer with short TTLs, while individual rank queries — personalised and lower volume — go to the sorted set directly.

## Comparisons & trade-offs

| Approach | Rank query | Update cost | Scale | Notes |
|---|---|---|---|---|
| Redis sorted set | O(log N) exact | O(log N) | 10s of millions/board | Canonical choice |
| DB index on score | O(N) count above | Index maintenance | Write-heavy pain | Rank = COUNT(score > mine) is slow |
| Sharded boards + merge | Approximate global | Spread | Very large | Top-N merge; exact rank hard |
| Score histogram | Approximate percentile | O(1) bucket increment | Huge | Good enough for percentile UI |
| Precomputed snapshots | Stale | Batch | Huge | Hourly/daily boards |

## Failure modes & traps
- Rank via SQL COUNT over millions of rows per profile view.
- Float score packing overflowing precision, corrupting tie-breaks at high scores.
- One global board key as a hot spot for writes and memory without sharding plan.
- Cheated scores written directly; validate server-side before ZADD.
- Weekly boards without expiry accumulating memory forever.
- Friends leaderboard implemented as per-user sorted sets updated on every score change.

## Interview follow-ups
**Q1: Design a global leaderboard for 100M players.** Redis sorted set cluster sharded by board/league, scores persisted in DB, top-N cached, rank via ZREVRANK; discuss memory per member.
**Q2: Exact rank vs percentile at huge scale?** Percentile from histograms is cheaper and often sufficient UX; exact rank needs the sorted set.
**Q3: How do ties rank?** Decide product rule (shared rank, earlier-first) and encode in score packing or secondary sort.
**Q4: Daily/weekly/all-time boards together?** Separate keys per window with TTLs; writes update each active board.

- Board keys include window and scope (global/weekly/region) to avoid collisions.

## Cheat sheet
- Redis ZSET: ZADD/ZREVRANK/ZREVRANGE all O(log N).
- ~100+ bytes/member; 30M members ≈ 3–4 GB.
- Pack tie-breakers into scores within float64 precision.
- Windowed boards = separate keys with expiry.
- Friends rank computed at read from friends' scores.
- Persist scores in DB; sorted set is a rebuildable index.

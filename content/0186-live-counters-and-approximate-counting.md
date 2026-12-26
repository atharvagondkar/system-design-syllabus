---
title: Live counters and approximate counting
group: 9 · Real-time & geo
order: 186
---
# Live counters and approximate counting

## Definition
Live counters track rapidly changing counts — views, likes, concurrent viewers, votes — displayed in near real time. Exact counting increments a durable counter per event; approximate counting uses probabilistic structures (HyperLogLog for distinct counts, Count-Min Sketch for frequencies, sampling, or batched aggregation) to trade small, bounded error for large savings in memory, write load, and cost.

## Intuition
A video view counter does not need to be exact to the unit while millions watch; "1.2M watching" with 1% error is fine, but a bank balance or inventory count must be exact. The design question is what the number is for: display, ranking, billing, or enforcement. Each use has an error budget, and spending exactness where approximation suffices wastes write capacity on the hottest rows in the system.

## Diagram

```
[Events] --> [Sharded counters] --> [Rollup] --> [Displayed count]
         \-> [HyperLogLog sketch] ------------> [Approx distinct count]
```

## How it works / Formal theory
Exact counters at scale avoid a single hot row by sharding: split the counter into N shards, increment a random shard, sum on read (or periodically roll up). Write load spreads; reads pay N-way aggregation, cached. Approximate distinct counting uses HyperLogLog: hash each ID, track leading-zero maxima in m registers; estimate cardinality with relative error about 1.04/√m — with m=16,384 registers (Redis PFADD/PFCOUNT, ~12 KB) error is ~0.81%. Count-Min Sketch estimates item frequencies in fixed memory with one-sided (over) estimates. Sampling counts 1-in-k events and multiplies, with variance growing for small counts. Batched aggregation buffers increments in memory/queue and flushes periodically, accepting staleness and loss-on-crash bounds.

```
HLL error ≈ 1.04 / sqrt(m)      m=16384 -> ~0.81%, memory ~12 KB
sharded counter: write O(1) to random shard, read O(N) sum (cache rollup)
sampling estimate = sampled_count x k, relative std ≈ sqrt(k / true_count)
```

Display counters often combine: exact-ish batched counts for totals, HLL for unique viewers, and smoothing so numbers do not jitter backwards — monotonic display is a product requirement even if estimates wobble.

## Worked example
Hypothetical: a live stream shows concurrent viewers and total unique viewers. Heartbeats from 2 million viewers every 30 seconds are 67k events/sec. Exact distinct counting stores every viewer ID in a set: 2M IDs, feasible but churn-heavy. HLL per stream uses 12 KB and gives unique viewers within ~1%. Concurrent viewers estimated from heartbeat sampling: count heartbeats in 10-second buckets with a sliding window, or maintain sharded counters incremented on join/decremented on leave with TTL cleanup for crashed clients. Likes on a viral post: 50k increments/sec against one row would serialise; buffer in Redis (INCR is fast, single-key still a hot spot) or shard into 100 counters and roll up every second for display, persisting totals to the database in batches. Billing-grade counts (ad impressions) use exact event logs with deduplication, reconciled offline — approximation is for display, not invoices.

Counter displays also need abuse resistance: view counts inflated by bots undermine trust and advertiser value. Deduplication windows, signed playback tokens, and anomaly detection on increment rates protect approximate counters just as they protect exact ones; approximation is about precision, not about accepting fabricated events.

Rollups for analytics follow a different path from display counters: raw events land in the warehouse for exact historical analysis, while display paths use the approximate structures. Keeping both avoids forcing one mechanism to serve real-time display and audited reporting, whose accuracy and latency requirements pull in opposite directions.

## Comparisons & trade-offs

| Method | Accuracy | Memory/write cost | Fits |
|---|---|---|---|
| Single exact counter | Exact | Hot row bottleneck | Low rate, must-be-exact |
| Sharded counter | Exact | Spread writes, sum reads | High-rate exact totals |
| Batched aggregation | Exact-ish, stale | Low write load | Display totals |
| HyperLogLog | ~1% distinct count | ~12 KB per counter | Unique viewers/visitors |
| Count-Min Sketch | Overestimates frequencies | Fixed small memory | Heavy hitters, trending |
| Sampling | Error grows for small counts | Very low | Huge streams, estimates |

## Failure modes & traps
- One hot counter row serialising writes for a viral entity.
- Approximate counts used for billing, quotas, or enforcement where error has legal/financial cost.
- Displayed numbers going backwards as estimates fluctuate; enforce monotonic display.
- HLL merge/intersection assumptions: HLLs merge for union, but intersection estimates are poor.
- Counter decrements for presence without TTL cleanup, drifting upward as clients crash.
- Sampling bias: sampling by time or client type skews estimates.

## Interview follow-ups
**Q1: Count unique viewers of a livestream with 10M viewers.** HyperLogLog per stream (12 KB, ~1% error) fed by join events; exact set only if per-user records are needed anyway.
**Q2: Like button at 100k clicks/sec on one post.** Sharded/batched counters, display rollup cached, persist asynchronously; dedupe per user in a separate structure if one-like-per-user matters.
**Q3: When must counting be exact?** Money, inventory, quotas, votes with legal weight — use transactional counters/event logs and reconcile.
**Q4: Concurrent viewers vs total views — different mechanisms?** Concurrency needs join/leave or heartbeat windows with expiry; totals are cumulative counters/HLL.

## Cheat sheet
- Match accuracy to purpose: display approximates, billing exacts.
- HLL: ~12 KB, ~0.81% error for distinct counts; merges for union.
- Shard hot counters; roll up for reads.
- Batch increments; accept bounded staleness for display.
- Enforce monotonic displayed numbers.
- Presence counters need TTL cleanup or they drift.

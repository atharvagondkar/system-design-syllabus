---
title: Latency numbers every engineer should know
group: 1 · Interview method & communication
order: 7
---
# Latency numbers every engineer should know

> 1.2 Estimation & API design · Priority P0

## Definition

Latency numbers are the order-of-magnitude costs of common operations — memory access, disk I/O, network round trips — used to judge whether a design's latency budget is physically plausible. They are not benchmarks to quote to three digits; they are a mental ruler spanning nine orders of magnitude, from ~1 ns (CPU cycle) to ~150 ms (intercontinental round trip).

## Intuition

Most latency arguments reduce to counting hops across this ruler. A design making five sequential database calls at 1 ms each cannot meet a 3 ms budget; a design requiring a cross-region round trip cannot meet a 20 ms budget, because light in fibre needs roughly 5 µs per kilometre one-way, so 10,000 km is ~50 ms before any software runs. Knowing the ruler lets you reject impossible designs instantly and place caches where they actually help.

## Diagram

```text
Fast                                                        Slow
 |                                                            |
 L1 ~1ns   RAM ~100ns   SSD ~100us   in-DC RTT ~0.5ms   HDD ~10ms
                                                            |
                              cross-region RTT ~70-200ms ---+
Budget check: sum serial hops; parallel hops cost the max, not sum.
```

## How it works / Formal theory

Canonical figures (Jeff Dean's list, modernised approximations):

```text
L1 cache reference                 ~1 ns
Branch mispredict                  ~15 ns
L2 cache reference                 ~4-15 ns
Mutex lock/unlock (uncontended)    ~15-25 ns
Main memory reference              ~100 ns
Compress 1 KB (fast codec)         ~2-3 us
Send 1 KB over 1 Gbps network      ~10 us
SSD random read (4 KB)             ~50-150 us
Read 1 MB sequentially from RAM    ~10-30 us
Read 1 MB sequentially from SSD    ~0.2-1 ms
Round trip within same datacentre  ~0.5 ms
HDD seek                           ~5-10 ms
Read 1 MB sequentially from HDD    ~10-20 ms
Round trip same continent          ~30-60 ms
Round trip cross-ocean             ~100-200 ms
```

Three consequences follow. First, **locality dominates**: RAM is ~1000x faster than SSD random read, which is ~50x faster than HDD seek; network RTT inside a datacentre (~0.5 ms) exceeds an SSD read, so "just call the service" is never free. Second, **sequential vs random** matters more than raw device speed for disks. Third, **bandwidth and latency scale differently**: sending 1 MB over 1 Gbps takes 8 ms of serialisation alone, so payload size enters latency directly.

Budget arithmetic:

```text
latency_total = sum(hop RTTs) + sum(processing) + queueing
p99 budget 200 ms, client in same region:
  DNS (cached) ~0-5 ms, TLS resumed ~1 RTT ~30 ms (mobile worse)
  edge->origin ~10 ms, app+cache ~5 ms, DB query ~2-10 ms
  leaves generous headroom -> spend it on one extra fan-out call, not ten
```

Tail effects compound: if each of 20 parallel calls has p99 = 100 ms, the chance at least one exceeds 100 ms is `1 - 0.99^20 ≈ 18%`, so the aggregate p99 is far worse than each part's p99.

## Worked example (hypothetical)

Hypothetical checkout API with p99 target 300 ms, users in one country, services in one region. Proposed flow: API gateway → auth service → pricing service → inventory DB → payment provider (external).

```text
gateway+TLS (resumed)      ~20 ms
auth call (in-DC RTT+work) ~3 ms
pricing call               ~5 ms
inventory query (indexed)  ~2 ms
payment provider (ext)     ~150-250 ms p99
------------------------------------------------
total p99                  ~180-280 ms  -> feasible, payment dominates
```

Insight to state: optimising the 2 ms query is pointless; the levers are payment-provider timeout/retry policy, parallelising auth with pricing validation where dependencies allow, and connection reuse to avoid repeated TLS handshakes (each ~1–2 RTT). If the same design were multi-region active-active with synchronous inventory writes across oceans, add 100–200 ms and the budget breaks — a physics argument, not a tuning problem.

## Comparisons & trade-offs

| Choice | Latency effect | Trade-off |
|---|---|---|
| In-process cache vs Redis | ~100 ns–µs vs ~0.5–1 ms RTT | Staleness, per-instance memory |
| SSD vs HDD storage | 50–150 µs vs 5–10 ms seek | Cost per GB |
| Same-AZ vs cross-region replica | ~0.5–2 ms vs 70–150 ms | Disaster-recovery scope |
| Sequential vs parallel fan-out | Sum vs max of hop latencies | Complexity, partial failure |
| Larger payload, fewer calls | Fewer RTTs, more serialisation | Bandwidth, cache efficiency |

## Failure modes & traps

- **Quoting averages**: p50 service latency with p99 user experience; always budget the tail.
- **Forgetting mobile networks**: last-mile RTT and loss add tens to hundreds of ms; datacentre numbers flatter.
- **Handshake amnesia**: new TCP+TLS per request adds 2–3 RTTs; keep-alive and session resumption exist precisely to avoid this.
- **Cache in another region**: a "cache" 80 ms away is slower than a local database query.
- **Serial fan-out**: ten 10 ms calls in sequence = 100 ms; parallelise or batch.

## Interview follow-ups

**Q: Why is cross-region strong consistency slow?**
A: Quorum writes wait for the farthest replica's RTT, 70–200 ms; no software removes fibre propagation delay.

**Q: Cache hit is 1 ms, DB query 3 ms — worth caching?**
A: For latency, marginal; for load reduction at high QPS, yes — hit ratio cuts DB QPS even when per-hit saving is small.

**Q: How fast is "fast" for a user?**
A: Under ~100 ms feels instant; 300 ms is a noticeable but acceptable page interaction; over 1 s needs feedback.

**Q: SSDs are fast — why cache in RAM at all?**
A: RAM random access ~100 ns vs SSD ~100 µs is still 1000x, and RAM avoids I/O queueing under load.

**Q: Where does queueing enter latency?**
A: Near saturation, waiting dominates service time; a 2 ms query at 95% utilisation can queue for tens of ms.

## Cheat sheet

- RAM ~100 ns; SSD random ~100 µs; HDD seek ~10 ms; in-DC RTT ~0.5 ms.
- Cross-continent RTT 30–60 ms; cross-ocean 100–200 ms; fibre ~5 µs/km one-way.
- Budget = sum of hops; check p99, including handshakes and mobile last mile.
- Fan-out tail: P(any of n calls > p99) = 1 − 0.99^n.
- Optimise the dominant hop; parallelise independent calls.

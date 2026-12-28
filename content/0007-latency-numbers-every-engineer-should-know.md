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

## Deep dive — derivations, edge cases and decision rules

### Propagation, serialisation and queueing: the three additive terms

Every latency figure decomposes into propagation, serialisation, processing, and queueing, and each term has a different cure. Propagation is distance over signal speed: light in fibre travels about $2 \times 10^8$ m/s, so one-way delay is roughly $5$ µs per kilometre and a round trip over distance $d$ kilometres cannot beat $10d$ µs. A $7{,}500$ km path therefore has a $75$ ms round-trip floor before routers, queues, or software add anything. Serialisation is payload over bandwidth, $8S/B$ for $S$ bytes on a $B$ bit/s link: $1$ MB on $100$ Mbit/s costs $80$ ms of pure transmission, which is why a fat response on a slow mobile link dwarfs server processing. Queueing is the treacherous term because it is non-linear in utilisation $\rho$; for a simple M/M/1 model mean response time inflates by $1/(1-\rho)$ over service time, so $\rho = 0.5$ doubles latency, $\rho = 0.9$ multiplies it tenfold, and $\rho = 0.99$ a hundredfold.

$$
L = \underbrace{\frac{2d}{v}}_{\text{propagation}} + \underbrace{\frac{8S}{B}}_{\text{serialisation}} + L_{\text{processing}} + \underbrace{\frac{\rho}{1-\rho} L_{\text{service}}}_{\text{queueing, M/M/1 mean}}
$$

Tail latency compounds across fan-out: if a request waits on $n$ independent parallel calls each with p99 latency $t$, the probability that at least one exceeds $t$ is $1 - 0.99^n$, reaching about $18\%$ at $n = 20$ and $63\%$ at $n = 100$. The aggregate p99 is therefore governed by the slowest of many, which is why hedged requests, deadlines, and partial results exist.

### Second worked example and sensitivity (hypothetical)

Hypothetical collaborative editor: keystrokes must appear on a collaborator's screen within $150$ ms at p95, with authors in Mumbai and Frankfurt, roughly $6{,}500$ km apart. Propagation alone gives a one-way floor near $33$ ms and a realistic routed path perhaps $55$ ms. Add client processing and rendering $20$ ms, server sequencing $10$ ms, and mobile or Wi-Fi last-mile jitter that can add $30$ ms at the tail, and the budget is already near $115$ ms with no retransmission. Sensitivity shows which levers matter: moving the sequencing server to a midpoint region can shave perhaps $15$ ms of detour; compressing each keystroke payload from $2$ KB to $200$ bytes saves almost nothing on broadband but about $14$ ms on a $1$ Mbit/s link; removing one synchronous database write from the broadcast path, persisting asynchronously instead, saves a full in-region round trip plus queueing, often $5$–$20$ ms at the tail. The impossible variant is instructive too: demanding $50$ ms end-to-end between those cities is below the propagation-plus-processing floor, so the honest answer is local echo with optimistic rendering and later reconciliation, not faster servers.

### Edge cases and failure analysis

Latency numbers mislead when treated as constants. SSD reads degrade under write pressure and garbage collection, so a $100$ µs device can deliver millisecond tails during compaction. Contended locks invert the table entirely: an uncontended mutex is tens of nanoseconds, while a lock held across a network call serialises every waiter behind a round trip. Garbage-collection pauses, CPU throttling in containers, and noisy neighbours inject pauses orders of magnitude above median service time, which is exactly the mass that p99 measures. Retries convert latency into load: a client timeout set below the server's p99 guarantees duplicate work on the slowest requests, raising utilisation, raising queueing, and pushing more requests past the timeout — the metastable failure loop. Clock-based measurement adds its own trap when client and server clocks differ, manufacturing negative or inflated hop latencies in traces.

### Decision rules and thresholds

Budget from physics upward: propagation floor first, then serialisation, then processing, then a queueing allowance that assumes peak utilisation stays below about $0.7$ on latency-critical tiers. If the target is below twice the propagation floor for the farthest user pair, move compute or data closer, or render optimistically; do not promise tuning. Parallelise independent hops, cap fan-out width, and set per-call deadlines whose sum respects the overall budget, with hedges only where spare capacity exists. Optimise the dominant term only: halving a $2$ ms query inside a $200$ ms budget is invisible, while removing one cross-region round trip is transformative. Quote every figure with its percentile and measurement point, or it is not a latency claim at all.

### Sources

- Dean, Latency Numbers Every Programmer Should Know (canonical list): https://gist.github.com/jboner/2841832/82fe487e68d6fcc354eac5cec5c72975b32493d0
- Dean and Barroso, The Tail at Scale, Communications of the ACM 56(2), 2013: https://research.google/pubs/the-tail-at-scale/

## Cheat sheet

- RAM ~100 ns; SSD random ~100 µs; HDD seek ~10 ms; in-DC RTT ~0.5 ms.
- Cross-continent RTT 30–60 ms; cross-ocean 100–200 ms; fibre ~5 µs/km one-way.
- Budget = sum of hops; check p99, including handshakes and mobile last mile.
- Fan-out tail: P(any of n calls > p99) = 1 − 0.99^n.
- Optimise the dominant hop; parallelise independent calls.

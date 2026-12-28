---
title: Percentiles: p50/p95/p99 and tail latency
group: 2 · Fundamentals
order: 28
---
# Percentiles: p50/p95/p99 and tail latency

> 2.2 Performance concepts · Priority P0

## Definition

A percentile latency pX is the value below which X% of requests complete: p50 (median) is the typical experience, p95/p99 describe the tail — the slowest 5%/1% of requests. Tail latency matters because at scale the tail is not rare: at 100k QPS, p99 means 1,000 requests every second are slower than that value, and heavy users hit the tail constantly.

## Intuition

Averages lie twice: they hide the tail, and they are dragged by outliers in unrepresentative ways. A service with mean 50 ms might have p50 20 ms and p99 2 s — most users fine, one in a hundred waiting two seconds, and those are disproportionately your most active users making the most requests. Designing to percentiles forces attention to the mechanisms that create tails: queueing, garbage collection, retries, slow dependencies, cache misses, lock contention.

## Diagram

```text
Requests sorted by latency:
p50 |---------- median
p95 |-------------------- 1 in 20 slower than this
p99 |------------------------------ 1 in 100 slower (tail)
Fan-out: 20 parallel calls, each p99=100ms -> P(any slow) ~ 18%
```

## How it works / Formal theory

Tail amplification across fan-out is the central maths. If a page makes n backend calls and each has p99 latency L, the probability at least one call exceeds L:

```text
P(any slow) = 1 - 0.99^n
n=10 -> 9.6%    n=50 -> 39%    n=100 -> 63%
```

So a page fanning out to 100 services experiences the p99 of a component on most loads; component p99 becomes page p50-ish. Mitigations: hedged requests (send duplicate after delay, take first response), tied requests, deadline budgets per call, caching, and reducing fan-out.

Percentiles do not average or add: the p99 of a sum is not the sum of p99s (usually less, since tails rarely align, unless correlated by shared causes like a slow AZ). Aggregate percentiles must be computed from histograms, not by averaging per-instance p99s — use mergeable histograms (e.g. Prometheus histograms, t-digest).

Sources of tail latency, roughly by frequency: queueing near saturation, GC pauses, cache misses to slow stores, retries against a struggling dependency, lock/connection-pool waits, noisy neighbours, disk/compaction stalls, cross-AZ/region calls on the slow path.

SLO formulation: "99% of requests < 300 ms over 30 days" defines an error budget of slow requests; burn-rate alerts catch regressions. Latency SLOs should be measured at the client or edge, not only server-side, or network and queueing outside the process vanish from the metric.

## Worked example (hypothetical)

Hypothetical product page: 30 backend calls in parallel, each p50 10 ms, p99 200 ms. Page latency is governed by the slowest call: P(at least one >200 ms) = 1 − 0.99^30 ≈ 26%. So roughly a quarter of page loads exceed 200 ms from backend tail alone, before network/render. Fixes ranked: cut fan-out (aggregate service, denormalised read model) 30→5 calls drops P to ~5%; hedged requests after 50 ms for the slowest calls; per-call deadlines with partial rendering (show page without recommendations); cache the tail-prone dependency. Each fix is a tail-specific mechanism — raising average capacity does nothing if the tail source is GC or a slow shard.

```text
component p99 200ms, fan-out 30 -> page >200ms on ~26% of loads
fan-out 5 -> ~5%;  hedging + deadlines -> tail bounded by budget
```

Little's Law cross-check: at 10k QPS and mean latency 50 ms, concurrency = 500; if p99 is 1 s, the slowest 1% hold connections 20x longer, inflating pool needs.

## Comparisons & trade-offs

| Metric | Tells you | Hides |
|---|---|---|
| Mean | Total work / capacity planning | User experience tail |
| p50 | Typical request | Everything painful |
| p95 | Common-case badness | Extreme tail |
| p99/p99.9 | Tail mechanisms, SLOs | Needs large samples to measure |
| Max | Worst observed | Noise, unrepresentative |

## Failure modes & traps

- **Averaging percentiles** across instances/time: mathematically invalid; merge histograms.
- **Server-side-only measurement**: excludes network, LB queueing, client render.
- **Small-sample p99.9**: at 100 QPS, p99.9 is one request per 10 s — noise, not signal.
- **Retries inflating tail**: retrying slow calls without deadline multiplies tail load.
- **Tail from shared cause**: AZ slowness correlates all calls; independence maths understates page tail.

## Interview follow-ups

**Q: Why not just use average latency?**
A: It hides the tail users feel and misleads capacity maths; percentiles plus mean together are honest.

**Q: Hedged requests — cost?**
A: Extra load (a few percent if hedge delay is set at p95); bounded by budget, huge tail win.

**Q: p99 fine, users still complain?**
A: Measure at client, segment by geography/device/endpoint; aggregate percentiles hide subpopulations.

**Q: How to set a latency SLO?**
A: From user perception and business impact: e.g. 99% < 300 ms; error budget governs release velocity.

**Q: Tail caused by GC pauses — fixes?**
A: Smaller heaps, concurrent collectors, allocation reduction, or hedge across instances so one pause doesn't stall the page.

## Deeper mechanics

Percentile-based alerting needs care to avoid noise and blindness. Alerting on p99 over short windows fires on tiny samples; burn-rate alerts over multiple windows (fast burn over an hour, slow burn over days) balance detection speed against false alarms. Segmenting percentiles by endpoint, region, client version and tenant tier prevents aggregate health from hiding a broken subpopulation — a p99 that is fine globally can be catastrophic for one region. Histograms with sensible bucket boundaries around the SLO threshold give accurate percentile estimates where decisions are made; exponential buckets waste resolution far from the target. Exemplars linking histogram buckets to trace IDs turn a percentile spike into a debuggable request. Finally, tail latency work should be prioritised by user impact: p99 on checkout outweighs p99 on an admin report, and error budgets per operation encode that priority so optimisation effort follows revenue and trust rather than whichever graph looks ugliest.

## Deep dive — derivations, edge cases and decision rules

### Percentiles are order statistics, with sample-size consequences

A percentile is defined through the cumulative distribution: p99 latency is the value $x$ such that $P(L \le x) = 0.99$. Estimating it from samples has a hard statistical floor — to observe the slowest 1% at all you need hundreds of samples, and to estimate p99.9 with any stability you need tens of thousands, because the expected number of samples beyond p99.9 in $n$ observations is $n/1000$. A service at 50 QPS generates 3,000 samples per minute, so its per-minute p99 rests on about 30 samples and its p99.9 on about 3; alerting on that p99.9 is alerting on noise. This is why percentile SLOs specify both a threshold and a window, and why burn-rate alerting over multiple windows beats threshold alerts on short-window percentiles.

Fan-out amplification follows from independence: if a request waits on $n$ parallel calls each exceeding latency $t$ with probability $q$, then

$$
P(\text{any call} > t) = 1 - (1-q)^n \approx nq \quad \text{for small } nq
$$

The approximation exposes the design lever: page-level tail probability is roughly the product of fan-out and per-call tail probability, so halving either halves the user's exposure. Hedging attacks $q$ directly: issuing a duplicate request after a delay set near p95 and taking the first response converts the tail probability to roughly the probability that both copies are slow, at a load cost near the fraction of requests that cross the hedge delay. Percentiles of sums behave counter-intuitively: the p99 of a sum of independent latencies is generally less than the sum of p99s, because independent tails rarely coincide, but shared causes — a slow availability zone, a contended lock, a GC pause on a shared host — correlate the tails and push the sum toward the pessimistic bound. Aggregation must therefore merge histograms, never average percentiles: averaging per-instance p99s weights a idle instance equally with a saturated one and discards the distribution shape entirely.

### Second worked example (hypothetical): sensitivity to fan-out and hedging

Hypothetical: a search page fans out to 40 shards, each with p50 8 ms and p99 120 ms. The probability at least one shard exceeds 120 ms is $1 - 0.99^{40} \approx 33\%$, so a third of searches wait beyond the component p99 even though every shard individually meets its target. Cutting fan-out to 10 shards through better partitioning drops that to about 9.6%. Hedging instead — duplicating shard requests still outstanding at 30 ms, roughly p95 — adds about 5% extra load while making a 120 ms outcome require both copies to be slow, with probability near $0.01^2$ per shard under independence, collapsing page-level exposure to well under 1%. Sensitivity to correlation is the caveat: if slowness comes from a shared network path, both copies stall together and hedging buys load without relief, which is why hedges should target different replicas in different failure domains.

### Edge cases and failure analysis

Segmentation failures hide tails inside healthy aggregates: a global p99 can look fine while one region, one client version, or one tenant tier suffers catastrophically, because percentiles over a mixture are dominated by the largest subpopulation. Always segment by endpoint, region, and client before declaring the tail healthy. Retry policies manufacture tail load: retrying the slowest 1% of requests against an already struggling dependency adds load exactly where the system is weakest, and without deadlines and retry budgets this becomes metastable failure. Queueing near saturation fattens the tail before it moves the median, so p50 stability during an incident is not reassurance. Histogram bucket choice silently caps accuracy: buckets far from the SLO threshold interpolate percentiles poorly where decisions are made, so place bucket boundaries densely around the threshold. Finally, optimising server p99 while network and rendering dominate user p99 is effort on the wrong term.

### Decision rules

- Set latency SLOs as percentile plus threshold plus window (for example 99% under 300 ms over 30 days), measured at the edge or client.
- Never average or sum percentiles across instances or services; merge histograms or t-digests, then compute.
- Budget fan-out explicitly: if $nq$ at your target percentile exceeds your error budget, reduce fan-out, hedge, cache, or render partially.
- Hedge only idempotent reads, after a delay near p95, to a different failure domain, with a global hedge budget capping extra load.
- Refuse to alert on percentiles whose window contains too few samples beyond the percentile; widen the window or lower the percentile.
- Segment percentiles by region, endpoint, and client version before concluding the tail is healthy.

### Sources

- [Dean and Barroso, The Tail at Scale, Communications of the ACM (2013)](https://doi.org/10.1145/2408776.2408794)
- [Prometheus documentation: Histograms and summaries](https://prometheus.io/docs/practices/histograms/)

## Cheat sheet

- p50 typical, p99 tail; at 100k QPS p99 = 1,000 slow req/s.
- Fan-out tail: P(any of n > p99) = 1 − 0.99^n; n=100 → 63%.
- Percentiles don't average/add; merge histograms.
- Tail fixes: less fan-out, hedging, deadlines, partial results, caching.
- Measure latency at the edge/client; SLO as percentile + window.

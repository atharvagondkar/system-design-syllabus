---
title: Load-balancing algorithms: round-robin, least-connections, weighted, power-of-two-choices
group: 3 · Load balancing & traffic
order: 44
---

# Load-balancing algorithms: round-robin, least-connections, weighted, power-of-two-choices

## Definition

Load-balancing algorithms decide which backend receives each new connection or request. Round-robin cycles through backends in order; weighted round-robin gives larger shares to bigger backends; least-connections picks the backend with fewest active connections (or requests); and power-of-two-choices (P2C) samples two backends at random and picks the less loaded, achieving most of the benefit of global least-loaded selection at O(1) cost without a central view. The right choice depends on request duration variance, backend heterogeneity, and how fresh the load signal is.

## Intuition

Round-robin is dealing cards evenly — fair only if every hand takes the same time to play. When some requests take 10 ms and others 10 s, even dealing leaves one backend buried while others idle. Least-connections looks at who is actually busy. P2C is the elegant compromise from queueing theory: asking just two random servers how busy they are and choosing the freer one collapses the maximum load dramatically compared with pure random choice, a result known as the power of two choices (Mitzenmacher, 1996).

## Diagram

```text
Requests --> Load balancer --+--> Backend A (load?)
                             +--> Backend B (load?)
                             +--> Backend C (load?)
Round-robin: blind rotation. Least-connections: fewest active.
Power-of-two-choices: probe 2 at random, pick less loaded (near-best).
```

## How it works / Formal theory

The maths: with n backends and random assignment, the most-loaded backend's excess over average grows like log n / log log n (balls into bins). With P2C, maximum load drops to log log n + O(1) — for practical fleets, near-perfect balance from two probes. Least-connections with a perfectly fresh global view is marginally better still, but the view is never fresh: balancers acting on stale counts herd onto the apparently-idlest backend, which is why production implementations add randomness (P2C), use exponentially weighted latency/outstanding-request scores (Envoy's peak-EWMA, Finagle's aperture), or penalise recently picked backends.

Signal choice matters as much as algorithm. Connection count is a poor proxy when connections multiplex (HTTP/2) or requests vary wildly in cost; outstanding requests is better; latency-aware scoring (EWMA of response time × outstanding) captures slow-but-not-busy backends, such as one suffering GC pauses or a noisy neighbour. Weights handle heterogeneous fleets during migrations: a backend with twice the CPU gets weight 2, and smooth weighted round-robin (NGINX's algorithm) interleaves picks to avoid bursts to the same host. Consistent hashing is a different family entirely — chosen when affinity matters more than balance, covered separately.

Failure and slow-start interaction: algorithms must exclude unhealthy backends quickly but reintroduce recovered ones gradually, because a freshly returned backend has zero connections and least-connections will flood it — the classic thundering herd onto a cold cache. Slow-start ramps its effective weight over tens of seconds. Similarly, when a backend slows down, least-connections naturally starves it of new work, which is protective, but can also mask the fault by keeping it just alive enough to pass health checks while contributing nothing.

```text
random: max load ≈ avg + log n / log log n
P2C:    max load ≈ avg + log log n + O(1)
score (peak-EWMA style) = ewma_latency x (outstanding + 1); pick lower of two sampled
```

```text
Request ─▶ balancer: sample backends {B3: 41 outstanding, B7: 12} ─▶ pick B7
           (round-robin would not look; least-conn would scan all backends)
```

## Worked example

Hypothetical: 50 backends each handle requests averaging 100 ms, but 1% take 5 s (report generation). At 5,000 requests/s, round-robin sends 100/s to each; the slow requests accumulate unevenly, and a backend unlucky enough to hold 30 concurrent 5-second jobs alongside normal traffic sees queueing delay push its p99 past 2 s while fleet-average utilisation is only 60%. Switching the L7 balancer to P2C on outstanding requests routes new work away from loaded backends automatically; in this hypothetical, p99 falls to about 350 ms with no extra capacity, because the problem was variance, not total load. Adding latency EWMA further avoids a backend whose disk is degrading before its connection count reflects it.

## Comparisons & trade-offs

| Algorithm | Signal used | Cost per pick | Handles variance | Weakness |
|---|---|---|---|---|
| Round-robin | None | O(1) | No | Ignores load and heterogeneity |
| Weighted RR | Static weights | O(1)–O(n) | No | Weights go stale |
| Least-connections | Active connections/requests | O(n) scan or heap | Yes | Herding on stale counts; cold-start flood |
| Power-of-two-choices | Two sampled load scores | O(1) | Yes | Needs a decent load metric |
| Peak-EWMA / latency-aware | EWMA latency × outstanding | O(1) with P2C | Yes, incl. slow nodes | Tuning decay; feedback loops |

## Failure modes & traps

- Using round-robin for wildly variable request costs and then adding capacity to fix what is actually an imbalance problem.
- Least-connections flooding a just-recovered or just-deployed backend because its count is zero; always pair with slow start.
- Balancing on connection count behind HTTP/2, where one connection may carry 100 concurrent streams and another carries one.
- Multiple independent balancers each doing global least-loaded on stale data, herding in synchrony onto the same backend.
- Static weights never revisited after instance-type changes, silently overloading smaller backends.

## Interview follow-ups

**Q: Why is P2C nearly as good as least-loaded?**

Queueing theory: the maximum load under two choices drops from log n/log log n excess to log log n. Intuitively, a backend only gets overloaded if it keeps winning comparisons, which requires it to look unloaded while actually filling up.

**Q: When does round-robin beat smarter algorithms?**

Homogeneous backends, uniform short requests, and no reliable load signal — plus it is perfectly predictable for cache locality patterns. Simplicity wins when variance is low.

**Q: How do you balance heterogeneous backends?**

Weights proportional to capacity, ideally adjusted by observed latency/error signals rather than static config alone, with slow start when weights change or nodes return.

**Q: What load signal would you use for gRPC?**

Outstanding RPCs combined with EWMA latency (peak-EWMA), sampled via P2C, ideally with server-reported load (ORCA) where available. Connection count is meaningless under multiplexing.

**Q: How does the algorithm interact with autoscaling?**

New backends must ramp via slow start, and balancers should not interpret scale-out as instant capacity. Also watch for oscillation: shedding load from slow nodes can hide the signal autoscalers need.

## Deep dive — derivations, edge cases and decision rules

The power-of-two-choices result is worth deriving rather than quoting. Assign $m$ unit jobs randomly to $n$ backends with $m=n$; the maximum load concentrates around $\log n / \log\log n$, so a fleet of 1,000 backends expects its busiest member to hold roughly three to four times the average in this sparse regime. With two choices, a backend reaches load $k$ only if both sampled candidates already have load at least $k-1$, which squares the relevant tail probability at each level and collapses the maximum to $\log\log n + O(1)$. The practical translation is that the second probe buys most of the achievable balance, while a global least-loaded scan buys a small further improvement at the cost of needing a fresh, shared view. In request-routing terms the sparse balls-into-bins model is an approximation, but the squaring intuition survives: overload requires repeated unlucky comparisons.

$$P(\text{chosen load} \ge k) \approx P(\text{a given backend load} \ge k-1)^2$$

Real balancers route a stream, not a single batch, so the load signal's freshness becomes part of the algorithm. If $b$ independent balancers each observe the same stale counts and all pick the apparently idlest backend, that backend receives a burst of about $b$ times the intended increment before the signal updates. Randomised sampling breaks the synchrony, and scoring by outstanding requests multiplied by an exponentially weighted latency estimate penalises backends that are slow rather than merely busy. The decay constant of that average is a genuine design parameter: too fast and the score chases noise, too slow and a degrading backend keeps receiving traffic for minutes. Weights enter multiplicatively, so a backend with twice the capacity should be compared on load per unit capacity, not raw outstanding count.

**Hypothetical sensitivity analysis.** Suppose 40 backends each sustain 250 requests per second, offered load is 8,000 requests per second, and request durations are lognormally distributed with a heavy tail. Round-robin delivers exactly 200 requests per second to each backend, yet queueing delay differs because the sum of service times landing on each backend varies; the unluckiest backend can exceed its effective capacity while the fleet average is 80%. Least-connections with a one-second-old signal from 10 balancer replicas herds in bursts, producing oscillation: a backend looks idle, receives a flood, looks overloaded, then starves. P2C on outstanding requests with latency weighting smooths both effects in this scenario, and the sensitivity to probe count is sharply diminishing — moving from one choice to two removes most imbalance, while four choices add little unless backends are highly heterogeneous. Sensitivity to signal choice is larger: balancing on connection count under HTTP/2 multiplexing can be nearly uncorrelated with work, so a better algorithm on a bad signal loses to a simpler algorithm on outstanding requests.

Edge cases include the cold backend with zero outstanding requests that every load-aware algorithm wants to flood, the slow backend that least-connections protects so effectively that health checks never see it fail, and retry storms in which the balancer's choices are correct but total offered load exceeds capacity, so balance merely distributes overload evenly. Weighted schemes fail quietly when instance types change and weights are not revisited. Affinity requirements conflict with all of these algorithms: hashing for cache locality deliberately sacrifices balance, and bounded-load variants are the compromise rather than an afterthought.

Decision rules: use round-robin only when request costs are uniform and backends homogeneous; use weighted variants when capacity differences are stable and known; default to P2C with an outstanding-request and latency-aware score for variable workloads. Pair any load-aware choice with slow start for returning backends and with outlier ejection for erroring ones, and cap the fraction of traffic any single decision epoch can redirect. Measure imbalance directly as the ratio of p95 backend utilisation to mean utilisation; if that ratio stays above roughly 1.2 under steady load, the algorithm or its signal, not fleet size, is the first thing to fix.

### Sources

- [Envoy load balancing architecture overview](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/load_balancing/load_balancing)
- [NGINX HTTP load balancing documentation](https://nginx.org/en/docs/http/load_balancing.html)

## Cheat sheet

- Round-robin: fair only when request costs are uniform.
- P2C: sample two, pick less loaded — near-optimal balance at O(1).
- Best signal: outstanding requests × EWMA latency, not raw connections.
- Pair any load-aware algorithm with slow start for returning backends.
- Herding comes from stale global views; randomness is the antidote.

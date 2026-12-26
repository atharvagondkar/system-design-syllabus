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

## Cheat sheet

- Round-robin: fair only when request costs are uniform.
- P2C: sample two, pick less loaded — near-optimal balance at O(1).
- Best signal: outstanding requests × EWMA latency, not raw connections.
- Pair any load-aware algorithm with slow start for returning backends.
- Herding comes from stale global views; randomness is the antidote.

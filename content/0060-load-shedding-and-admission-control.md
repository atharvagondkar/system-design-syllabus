---
title: Load shedding and admission control
group: 3 · Load balancing & traffic
order: 60
---

# Load shedding and admission control

## Definition

Load shedding is deliberately rejecting or degrading some requests when a system is overloaded, to protect latency and success rate for the rest; admission control is the broader discipline of deciding, before work starts, whether to accept it based on current capacity signals. The alternative — accepting everything and queueing — collapses under overload: latency explodes, timeouts trigger retries, goodput (successful useful work) falls toward zero even as utilisation sits at 100%. Shedding keeps the system on the productive side of that collapse.

## Intuition

A lifeboat has a rated capacity; overloading it sinks everyone, while taking the rated number saves those aboard. Servers behave the same way past saturation: queueing delay grows nonlinearly as utilisation approaches 100%, every request slows, clients time out and retry, and the system spends its capacity on work whose callers have already given up. Shedding early, cheaply, and selectively — drop low-priority work, reject with a fast retryable error — preserves goodput for admitted requests.

## Diagram

```text
Traffic spike --> Admission control --admit--> Service (at capacity)
                       |
                       +--shed low priority--> 429/503 + Retry-After
Protect latency for admitted work; shed early, cheaply, by priority.
Queueing everything converts overload into timeouts for everyone.
```

## How it works / Formal theory

Signals for admission decisions: concurrency in flight versus a limit (adaptive concurrency limits, Netflix-style, adjust the limit based on observed latency using TCP-Vegas-like algorithms), queue depth/wait time, CPU saturation, downstream health, and request priority/deadline. Static concurrency limits derived from load testing are a good start; adaptive limits track changing capacity (deploys, dependency slowdowns) without manual tuning. The maths is queueing theory: as utilisation ρ → 1, waiting time scales like ρ/(1−ρ), so at 90% utilisation waits are ~9× service time and at 99% ~99×. Operating targets and shedding thresholds must leave headroom, typically shedding before saturation, not after latency has already exploded.

Selectivity is what makes shedding a product feature rather than random failure: shed by priority (free tier before paid, background before interactive, health-insensitive features before core), by cost (expensive reports before cheap reads), and by deadline (requests already too old to succeed). Degradation ladders help: disable recommendations, serve stale cache, reduce result quality, then reject. Rejection must be cheap and explicit — fast 429/503 with Retry-After at the edge, before expensive work starts — because shedding after doing half the work wastes the capacity you were protecting. Client behaviour completes the loop: jittered backoff on shed responses, or shedding triggers retry storms.

Admission control also applies at finer grain: per-tenant concurrency caps, per-endpoint limits for expensive operations, database connection admission, and queue-based levelling for batch work. The metrics that matter are goodput and latency of admitted requests, shed rate by class, and time-to-recover after overload — not raw utilisation, which looks 'efficient' precisely when the system is collapsing.

```text
wait_time ∝ rho / (1 - rho)   (explodes as utilisation -> 100%)
goodput collapse: accept-all + timeouts + retries => useful work -> 0
shed early + cheap + selective (priority, cost, deadline)
```

```text
Load spike ─▶ admission control: admit up to concurrency limit ─▶ backends stay fast
                     └─ excess: fast 503 + Retry-After (low priority first)
```

## Worked example

Hypothetical: a service handles 10,000 requests/s at 100 ms average with 1,000 concurrent slots (Little's Law). A marketing push triples arrivals to 30,000/s. Accepting everything, queues grow by 20,000/s; within 5 s, queue wait exceeds 10 s, clients time out at 2 s and retry, and measured goodput falls below 3,000/s despite 100% CPU — most work is done for callers who already left. With admission control capping concurrency at 1,100 and shedding excess at the edge with 503 + Retry-After, admitted requests keep ~120 ms latency, goodput stays near 9,500/s, and shed clients retry with jitter over the following minute as the spike passes. Prioritising paid-tier traffic in admission keeps revenue-bearing requests in the admitted set throughout.

## Comparisons & trade-offs

| Mechanism | Signal | Granularity | Strength | Risk |
|---|---|---|---|---|
| Static concurrency limit | In-flight count | Per instance/endpoint | Simple, predictable | Stale as capacity changes |
| Adaptive concurrency (Vegas-style) | Latency gradient | Per dependency/instance | Self-tuning | Tuning/oscillation |
| Priority shedding | Request class | Global | Protects what matters | Starving low tiers indefinitely |
| Queue-wait timeout | Age in queue | Per request | Drops doomed work | Needs deadline propagation |
| Rate limiting | Arrival rate | Per client/tenant | Fairness, quotas | Does not react to capacity loss |

## Failure modes & traps

- Accepting all traffic and queueing unboundedly, then discovering goodput collapse during the first real spike.
- Shedding randomly instead of by priority/cost, dropping checkout requests while serving background analytics.
- Rejecting after expensive work has started, wasting the capacity shedding exists to protect.
- 503s without Retry-After or client backoff, converting shedding into a retry storm.
- Setting limits at 100% utilisation with no headroom, so queueing delay has already exploded before shedding starts.

## Interview follow-ups

**Q: Load shedding vs rate limiting?**

Rate limiting enforces per-client fairness/quotas based on arrival rate; shedding protects the system based on current capacity signals. You need both: limits for fairness, shedding for survival.

**Q: How do adaptive concurrency limits work?**

They adjust the in-flight limit up when latency is near baseline and down when queueing appears, similar to TCP congestion control — tracking real capacity through deploys and dependency changes.

**Q: What do you shed first?**

Lowest priority, highest cost, and already-expired requests; degrade optional features before rejecting core ones. Define the ladder with product before the incident.

**Q: How do clients cooperate?**

Honour Retry-After with jittered exponential backoff, cap retries, and treat shed responses as a signal to slow down rather than switch endpoints and hammer elsewhere.

**Q: What metrics prove shedding works?**

Goodput and admitted-request latency during overload, shed rate by class, and recovery time. Utilisation alone proves nothing.

## Deep dive — derivations, edge cases and decision rules

### Mechanism and capacity derivation

Admission control exists because latency is nonlinear in utilisation. For a simple queue with utilisation $\rho$ (arrival rate over service rate), mean waiting time scales as

$$
W_q \propto \frac{\rho}{1-\rho} \times S,
$$

where $S$ is mean service time. At $\rho = 0.5$ the multiplier is $1$; at $\rho = 0.9$ it is $9$; at $\rho = 0.99$ it is $99$. Capacity planning that targets high utilisation is therefore buying throughput with tail latency at a ruinous exchange rate, and the admission threshold should be set where the latency budget, not the hardware, says stop. Concurrency is the practical control variable: by Little's law, in-flight requests $L = \lambda W$, so capping concurrency caps the product of throughput and latency, and a concurrency limit derived from load testing (the knee where latency departs from flat) keeps the system on the productive side. Adaptive limits estimate that knee continuously: Netflix-style gradient algorithms compare current round-trip time against the observed minimum (queue-free) latency and adjust the limit up when latency is near minimum and down as queueing appears, in the spirit of TCP Vegas — the limit tracks capacity changes from deploys, dependency slowdowns, or instance loss without manual retuning.

Goodput collapse is the failure being prevented. When offered load exceeds capacity and everything is admitted, queues grow until requests exceed client deadlines; clients retry, adding load; servers spend capacity completing work whose callers have left. Useful throughput can fall far below capacity even at 100% utilisation. Shedding a fraction $f$ of arrivals at the edge, where $f \geq 1 - \mu/\lambda$ for service capacity $\mu$, restores $\rho \leq 1$ for admitted work and keeps goodput near $\mu$ — rejecting early is what makes the remaining capacity useful.

### Second worked example (hypothetical sensitivity analysis)

Hypothetical: a service completes $\mu = 8{,}000$ requests/s at 60 ms mean latency when unloaded, implying about 480 concurrent requests at full useful throughput. A spike brings $\lambda = 14{,}000$/s. Admitting everything, the queue grows by 6,000/s; after 2 s, queued requests wait over a second, clients with 500 ms deadlines abandon and retry, and measured goodput drops below 4,000/s. Shedding at the edge to admit 8,400/s (shedding 40%, slightly above the minimum $1 - 8000/14000 \approx 43\%$ adjusted for headroom targets) keeps admitted latency near 70 ms and goodput near 8,000/s. Sensitivity to the utilisation target: admitting to $\rho = 0.95$ instead of $0.85$ gains about 12% throughput but multiplies queueing delay roughly threefold ($\rho/(1-\rho)$ goes from about 5.7 to 19), which may breach the latency SLO that justified the service's existence. Sensitivity to priority mix: if 30% of traffic is sheddable background work, shedding all of it covers most of the excess and interactive traffic is untouched; if sheddable work is only 5%, priority shedding alone cannot restore $\rho \leq 1$ and paying traffic will be rejected too — the degradation ladder must be sized against realistic overload, not hoped-for composition.

### Edge cases and failure analysis

Shedding health checks or the control plane's own traffic can trigger failover into an equally overloaded fleet, so liveness signals need their own protected path. Priority systems starve: low-priority work shed during a long overload may include jobs with their own deadlines (billing runs, compliance exports) that become emergencies later, arguing for minimum guaranteed shares per class. Signals lag: CPU-based admission reacts after saturation, queue-wait-based signals react earlier but need deadline propagation to know which queued requests are already doomed. The bottleneck may be downstream — admitting based on local concurrency while a database is the constraint merely moves the queue — so admission should incorporate downstream latency or explicit backpressure signals. Autoscaling interacts badly if shedding hides demand signals: the fleet never scales because admitted load looks flat, so shed rate must feed the scaler as unmet demand. Finally, clients that retry shed requests immediately without jitter convert shedding into a retry amplifier; the 503 contract only works with `Retry-After` and client compliance.

### Decision rules and thresholds

- Set admission limits at the latency knee from load tests, typically $\rho$ around 0.7–0.85 for latency-sensitive services, not near saturation.
- Shed early, cheaply, and by priority/cost/deadline; reject before expensive work starts, with 503/429 plus `Retry-After`.
- Prefer adaptive concurrency limits where capacity changes often; validate they converge without oscillation under step load.
- Guarantee minimum shares for low-priority classes and protect health/control traffic from shedding.
- Feed shed rate to autoscaling and alerting as unmet demand; judge the system on admitted goodput and latency, never raw utilisation.

### Sources

- [Google SRE Book: Handling Overload](https://sre.google/sre-book/handling-overload/)
- [Netflix concurrency-limits](https://github.com/Netflix/concurrency-limits)

## Cheat sheet

- Past saturation, accept-all collapses goodput; shedding preserves it.
- Wait ∝ ρ/(1−ρ): shed before saturation, keep headroom.
- Admit by concurrency/priority/cost/deadline; reject early, cheap, explicit.
- 503 + Retry-After + client jittered backoff closes the loop.
- Adaptive concurrency limits track changing capacity automatically.

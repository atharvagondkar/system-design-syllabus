---
title: RED and USE methods
group: 12 · Observability
order: 238
---
# RED and USE methods

## Definition
RED and USE are checklists for choosing metrics. RED, for request-driven services, tracks Rate (requests per second), Errors (failed requests per second or ratio), and Duration (latency distribution). USE, for resources, tracks Utilisation (fraction of time the resource is busy), Saturation (queued/waiting work), and Errors (resource-level error events). Together they prevent the two classic blind spots: a service dashboard with no user-facing health signal, and a host dashboard that shows CPU but not the queue forming behind it. They complement Google's four golden signals (latency, traffic, errors, saturation), which RED+USE essentially operationalise per service and per resource.

## Intuition
RED asks 'is the service doing its job for callers?' USE asks 'is the underlying resource about to become the reason it cannot?' A checkout API can show healthy CPU (USE fine) while error rate climbs from a bad deploy (RED catches it); conversely p99 latency can degrade (RED symptom) because disk saturation queues I/O (USE cause). Instrumenting both layers turns incident triage from guesswork into reading two short lists.

## Diagram

```
RED (services):  Rate, Errors, Duration
USE (resources): Utilisation, Saturation, Errors
[Dashboard] --> RED row on top, USE below for cause
```

## How it works / Formal theory
**RED in detail.** Rate: requests/s per endpoint/operation, split by caller class if useful — the denominator for everything. Errors: count and ratio of failed requests, distinguishing server errors (5xx, timeouts) from client errors (4xx) which may still signal abuse or a broken client release. Duration: histogram of latency, reported as p50/p95/p99, and ideally split success vs error (fast failures can mask slow successes in a blended percentile). RED per service and per dependency call: your service's RED shows user impact; client-side RED per downstream shows which dependency is hurting you.

**USE in detail.** For each resource — CPU, memory, disk, network, connection pools, thread pools, file descriptors, GPU: Utilisation = busy time / elapsed time; Saturation = queue length or wait time (run-queue length, pool waiters, disk await); Errors = drops, retransmits, OOM kills, ECC errors. Saturation is the leading indicator: utilisation at 70% with a growing queue is already hurting latency, because queueing delay grows non-linearly as utilisation approaches 100% (for an M/M/1 queue, mean wait scales as ρ/(1−ρ): at ρ=0.5 wait ≈ service time, at ρ=0.9 it is 9x service time, at ρ=0.99, 99x).

```
mean response time ≈ service time / (1 - utilisation)   [M/M/1 intuition]
```

**Applying them.** Every service dashboard: RED row on top. Every resource panel: USE triple. Alerts primarily on RED symptoms (error ratio, p99 vs SLO) with USE as diagnostic context and capacity warnings. Cardinality discipline applies: RED by endpoint template (`/users/{id}`), never by raw URL or user ID.

**Limits.** RED says nothing about correctness of successful responses (200 OK with wrong data), business KPIs, or batch/async work — queues need depth/age-of-oldest-message metrics, pipelines need freshness. USE needs resource inventory; in serverless/managed services many resources are invisible, so saturation proxies (throttles, concurrency limits, queue age) substitute.

## Worked example
Hypothetical: an API's p99 rises from 250 ms to 900 ms during a sale; rate is 3x normal, error ratio flat at 0.1%. RED localises to `POST /orders` only. USE panels: app CPU 55%, memory fine, but database connection pool utilisation 100% with 140 waiters queued and pool wait time p95 600 ms. Diagnosis: pool size 50, each order holds a connection 80 ms average → max throughput 50/0.08 = 625 orders/s, but arrival rate is 900/s, so the queue grows unboundedly during the peak. Fixes in order: raise pool size cautiously (checking DB max connections and CPU), shorten transaction hold time (move a fraud API call out of the transaction, cutting hold to 25 ms → capacity 2,000/s), and add pool-wait saturation alerting at p95 > 50 ms. The numbers are illustrative; the method — RED symptom, USE cause, queueing arithmetic — is the reusable part.

## Comparisons & trade-offs
| Framework | Applies to | Signals | Question answered | Blind spot |
|---|---|---|---|---|
| RED | Services/requests | Rate, Errors, Duration | Are callers being served well? | Resource cause; correctness |
| USE | Resources | Utilisation, Saturation, Errors | Which resource constrains us? | User impact |
| Golden signals | Services | Latency, Traffic, Errors, Saturation | Overall service health | Per-resource detail |
| Queue metrics | Async/batch | Depth, age of oldest, throughput | Is work keeping up? | Per-request latency |

## Failure modes & traps
- **Averaging duration** instead of histograms/percentiles; the tail is where users churn.
- **Blending success and error latency**, letting fast 500s hide slow 200s.
- **Utilisation without saturation**: 80% CPU sounds safe while run-queue latency already hurts.
- **RED only at the edge**, not per dependency, so the failing downstream is invisible.
- **Alerting on USE causes** (CPU > 80%) paging humans for non-problems while RED symptoms go unalerted.
- **High-cardinality RED labels** (raw paths, user IDs) exploding metrics cost.

## Interview follow-ups
**Q: RED or golden signals — which to implement?** A: They overlap: golden signals are latency/traffic/errors/saturation; RED is rate/errors/duration per service with USE covering saturation per resource. Pick one vocabulary team-wide; completeness matters more than the acronym.

**Q: Why is saturation more urgent than utilisation?** A: Queueing delay explodes as utilisation nears 100% — wait scales roughly as ρ/(1−ρ). Saturation (queue/wait) measures the user-visible consequence directly and leads utilisation as a warning.

**Q: How does RED apply to a Kafka consumer?** A: Adapt: rate = messages consumed/s, errors = processing failures/DLQ rate, duration = processing time plus consumer lag/age-of-oldest as the saturation analogue. The spirit — throughput, failure, latency — transfers.

**Q: What do you alert on?** A: RED symptoms tied to SLOs (error ratio, p99 latency burn) page humans; USE thresholds create capacity tickets or context. Paging on CPU alone trains people to ignore pages.

**Q: Client-side or server-side RED for dependencies?** A: Both. Server-side shows the dependency's health; client-side shows what your service actually experiences including network and pool waits — discrepancies between them are diagnostic gold.

## Deep dive — derivations, edge cases and decision rules

**Queueing variability is the missing term.** The simple response-time formula $R = S/(1-\rho)$ assumes Poisson arrivals and exponential service (M/M/1). Real services have bursty arrivals and heavy-tailed service times, and Kingman's approximation for a G/G/1 queue shows why saturation bites earlier than utilisation suggests:

$$W_q \approx \frac{\rho}{1-\rho} \cdot \frac{c_a^2 + c_s^2}{2} \cdot S$$

where $c_a$ and $c_s$ are the coefficients of variation of inter-arrival and service times. If service times are highly variable ($c_s = 3$, common when a fast cache path mixes with a slow database path), the variability factor is $(1 + 9)/2 = 5$, so queueing wait is five times the M/M/1 prediction at the same utilisation — a resource at $\rho = 0.6$ behaves like the textbook queue at $\rho \approx 0.88$. Little's law, $L = \lambda W$, connects the RED and USE views: concurrency $L$ implied by rate $\lambda$ and duration $W$ must fit inside thread-pool and connection-pool sizes, so RED numbers alone predict USE saturation before it is measured. Error ratio completes the picture via burn rate: an error ratio $e$ against SLO budget $e_{\text{SLO}}$ consumes budget at rate $e / e_{\text{SLO}}$, and alerting on burn rate over two windows (fast and slow) separates incidents from noise better than any fixed error threshold.

**Hypothetical second example.** Take a hypothetical image-resizing API at 1,200 requests per second, mean service time 40 ms, running on 64 workers. Utilisation is $\rho = \lambda S / c = 1200 \times 0.04 / 64 = 0.75$, which looks comfortable. But if 2% of images are huge and take 2 seconds, $c_s$ rises sharply; suppose the variability factor is 4. Kingman then predicts mean queue wait near $3 \times 4 \times 40\text{ ms} = 480$ ms at the bottleneck worker pool, matching a p99 complaint despite 75% utilisation. Sensitivity check: doubling workers to 128 halves $\rho$ to 0.375 and cuts the $\rho/(1-\rho)$ term from 3 to 0.6, a 5x wait reduction, whereas halving mean service time by caching also halves $\rho$ but additionally halves $S$ in the formula, giving roughly a 10x wait reduction — optimising the slow tail beats adding capacity. Conversely, if arrival burstiness doubles ($c_a$ from 1 to 2), wait rises by about 50% with no change in average rate, invisible to utilisation dashboards.

**Edge cases beyond the usual list.** Retries inflate measured rate and mask errors: client-side RED shows success while server-side rate triples, so the two views must be compared, not chosen between. Autoscaling hides utilisation by adding capacity, converting a saturation problem into a cost problem that USE panels normalised per-instance will not show. CPU throttling in containers produces saturation (throttled time) at modest utilisation, and steal time on shared hosts does the same. Rate limiting returns fast 429s that improve duration percentiles while users are being rejected, so duration must be read alongside error ratio by status class. Finally, a downstream quota — an API key limit, a connection cap at a managed database — is a resource with saturation but no visible utilisation on your hosts.

**Decision rules.** If utilisation is moderate but saturation is nonzero, then measure service-time variability before adding capacity, because Kingman's factor may explain the queue. If RED duration degrades while every USE panel is calm, then suspect a downstream quota or lock, because the contended resource is not on your host list. If client and server rate diverge, then treat retries as the incident, because amplification converts partial failure into overload. If error burn rate exceeds threshold on both fast and slow windows, then page, because single-window alerts either flap or arrive late. If duration improves while 429 or 503 ratio climbs, then distrust the percentile, because fast rejections flatter latency. If concurrency from Little's law approaches pool size, then raise an alert on predicted saturation, because the queue is arithmetic, not speculation.

### Sources
- [Brendan Gregg, The USE Method](https://www.brendangregg.com/usemethod.html)
- [Google SRE Book, Monitoring Distributed Systems (golden signals)](https://sre.google/sre-book/monitoring-distributed-systems/)

## Cheat sheet
- RED per service/dependency: Rate, Errors (ratio), Duration (p50/p95/p99 histogram, split by outcome).
- USE per resource: Utilisation, Saturation (queue/wait), Errors — saturation is the leading indicator.
- Queueing intuition: response ≈ service/(1−ρ); ρ=0.9 → 10x, ρ=0.99 → 100x.
- Alert on RED symptoms/SLO burn; use USE for diagnosis and capacity.
- Async work: depth + age-of-oldest-message replaces request duration.

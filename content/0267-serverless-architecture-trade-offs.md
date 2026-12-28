---
title: Serverless architecture trade-offs
group: 13 · Architecture patterns
order: 267
---
# Serverless architecture trade-offs

> 13.2 Tenancy, regions & platforms · Priority P1

## Definition

Serverless, in the Function-as-a-Service (FaaS) sense, means the provider runs short-lived, event-triggered functions on infrastructure it provisions, scales, and bills per invocation and per unit of allocated memory-time. AWS Lambda, Google Cloud Functions / Cloud Run functions, and Azure Functions are the canonical examples; container-based scale-to-zero platforms such as Cloud Run and AWS App Runner sit on the same spectrum with longer runtimes and fewer packaging constraints. The defining properties are: no server management, automatic scaling from zero to a concurrency ceiling, stateless execution environments that may be reused or discarded, and a hard maximum duration (15 minutes on Lambda).

## Intuition

FaaS trades control for elasticity. You stop paying for idle capacity and stop operating patching, placement, and autoscaling — but you accept cold starts, per-request overhead, constrained local resources, and pricing that punishes steady high utilisation. The right mental model is a taxi meter versus owning a car: perfect for spiky, infrequent, or unpredictable trips; expensive and restrictive for a commute you make all day at full load.

## Diagram

```
[Event/request] --> [FaaS: scale to zero, per-invocation] --> [Managed svc]
   cost = requests + GB-seconds; wins at low duty cycle, cold starts apply
```

## How it works / Formal theory

An invocation arrives via a trigger (HTTP gateway, queue, object-store event, schedule). If a warm execution environment exists it is reused — global variables and `/tmp` survive, which is both an optimisation and a correctness hazard. Otherwise the provider provisions a microVM/container, loads the runtime and code, runs initialisation, then the handler: that extra latency is the cold start, typically tens of milliseconds for small interpreted functions and seconds for large JVM or ML packages. Concurrency is the scaling unit: each environment handles one request at a time (Lambda model), so required concurrency follows Little's law:

```
concurrency = arrival_rate (req/s) x mean_duration (s)
monthly_cost ~= invocations x price_per_request
              + invocations x duration_s x memory_GB x price_per_GB_second
break-even duty cycle: FaaS wins while utilisation < roughly 20-35%
  of an always-on instance of equivalent capacity (price-dependent)
```

Account/region concurrency quotas cap total parallelism; exceeding them yields throttles (HTTP 429 / `TooManyRequestsException`), and one runaway function can starve siblings unless reserved concurrency partitions the pool. Provisioned concurrency and SnapStart-style snapshotting buy back cold-start latency at the price of paying for idle warmth. Downstream, FaaS fan-out is a classic connection-storm source: 1,000 concurrent functions each opening a database connection will exhaust a relational database, which is why RDS Proxy / connection pooling tiers exist.

## Worked example

Hypothetical: an image-thumbnail pipeline processes uploads. Average load is 20 images/s, peaks hit 800/s for ten minutes after marketing pushes, each job runs 0.8 s at 1 GB. Peak concurrency = 800 × 0.8 = 640 environments; average concurrency is only 16. Daily invocations ≈ 20 × 86,400 ≈ 1.73M; GB-seconds ≈ 1.73M × 0.8 × 1 ≈ 1.38M GB-s/day. At illustrative Lambda-like prices (~$0.20 per million requests, ~$0.0000167 per GB-s) that is roughly $0.35 + $23 ≈ $23/day, with zero idle cost overnight. An always-on fleet sized for the 640-concurrency peak would idle at ~2.5% utilisation — clearly worse. Flip the profile to a steady 600/s all day and the same maths gives ~$700/day in GB-seconds alone, where reserved containers or VMs win comfortably. The interview move is to compute duty cycle before naming a platform.

## Comparisons & trade-offs

| Dimension | FaaS | Containers (K8s/Cloud Run) | VMs |
| --- | --- | --- | --- |
| Scaling unit | Invocation/concurrency | Replica/pod | Instance |
| Idle cost | Zero (scale to zero) | Low–medium | Full |
| Cold start | 10ms–seconds | Seconds (image pull) | Minutes |
| Max duration | ~15 min | Hours/days | Unbounded |
| Cost at steady load | Highest per unit | Medium | Lowest (reserved) |
| Ops burden | Minimal | Moderate | Highest |
| Lock-in | Highest (triggers, IAM, limits) | Portable images | Most portable |
| Local state/GPU | Tiny `/tmp`, rare GPU | Volumes, GPU nodes | Full control |

## Failure modes & traps

- **Cold-start tail latency**: p99, not p50, is where new environments appear — exactly during traffic spikes when you can least afford it.
- **Concurrency exhaustion**: a retry storm or a slow downstream inflates duration, which inflates concurrency (Little's law), which hits the quota and throttles unrelated functions.
- **Connection storms** into databases and third-party APIs with their own rate limits.
- **Retry semantics differ by trigger**: async invocations retry automatically (risking duplicates), synchronous ones do not; handlers must be idempotent either way.
- **Timeout and payload ceilings**: 15-minute cap, ~6 MB sync payload on Lambda; large payloads belong in object storage with a pointer passed instead.
- **Cost surprise**: a recursive trigger loop (function writes to the bucket that triggers it) bills per invocation until someone notices; set billing alarms and concurrency caps.
- Assuming warm-environment state is reliable storage, or conversely leaking tenant data through reused globals.

## Interview follow-ups

**Q: When would you refuse serverless for an API?** A: Steady high QPS with tight p99 (cold starts), long-running or streaming connections, heavy local compute/GPU, or when per-request cost at measured duty cycle exceeds a container fleet — show the break-even arithmetic.
**Q: How do you protect a database from Lambda fan-out?** A: Connection proxy/pooler, cap reserved concurrency to what the DB can absorb, queue-based smoothing (SQS) to convert bursts into drain rate, and idempotent writes.
**Q: How do you cut cold starts?** A: Smaller packages, lighter runtimes, provisioned concurrency for the hot path, snapshotting, keeping init code lazy, and measuring init duration separately from handler duration.
**Q: Vendor lock-in — real or overstated?** A: Code ports easily; triggers, IAM policies, event schemas, and operational tooling do not. Isolate provider SDK calls behind adapters if exit cost matters.
**Q: A function is throttled at peak. Diagnosis order?** A: Check account concurrency quota vs reserved allocations, duration inflation from downstream latency, retry amplification, then raise quota or shed load with a queue.

## Deep dive — derivations, edge cases and decision rules

The break-even between functions and always-on containers is a duty-cycle derivation. Let a workload need peak concurrency $C$ environments, each costing $p_f$ per second while executing under FaaS pricing, versus a container fleet provisioned for the same peak at $p_c$ per second whether busy or not. If average concurrency is $\bar{C}$, define duty cycle $d=\bar{C}/C$. FaaS wins while $d \cdot C \cdot p_f < C \cdot p_c$, that is while $d < p_c/p_f$; since per-unit FaaS compute typically costs two to four times reserved container compute, the crossover sits near $d \approx 0.25$–$0.5$ before request fees. Memory couples into this because most FaaS platforms allocate CPU proportionally to configured memory $M$, so duration $t(M)$ often falls as $M$ rises, and the billed product $M \cdot t(M)$ can stay nearly flat — or even improve — at higher memory settings for CPU-bound code.

$$d^{*}=\frac{p_c}{p_f}, \qquad \text{GB-seconds}=N \cdot t(M) \cdot M, \qquad C=\lambda \cdot t$$

Cold starts obey a similar probabilistic logic. If environments are recycled after an idle lifetime $\tau$ and requests arrive as a Poisson process at rate $\lambda$ per function, the chance a given request finds no warm environment rises sharply when $\lambda \tau \ll 1$; conversely, under steady load the cold fraction is roughly the rate of scale-up events divided by total requests, which is why p99 latency, not p50, carries the cold-start signature during ramps. Provisioned concurrency converts that tail risk into a fixed idle bill, reintroducing exactly the cost FaaS was chosen to avoid, so it should be bought only for the concurrency level that is almost always warm.

**Second hypothetical example.** Consider, hypothetically, a partner-webhook receiver averaging 120 requests per second around the clock, each invocation running $t=0.25$ s at $M=0.5$ GB. Monthly invocations are $120 \times 2.59\times10^6 \approx 311$ million, and GB-seconds are $311\text{M} \times 0.25 \times 0.5 \approx 38.9$ million, costing roughly 650 dollars at illustrative Lambda-like prices plus about 62 dollars in request fees. Mean concurrency is only $120 \times 0.25 = 30$, so a modest container fleet could serve this steadily, and FaaS is buying elasticity the workload never uses. Sensitivity check: if a downstream dependency slows and duration doubles to $0.5$ s, GB-seconds and concurrency both double, the bill approaches 1,360 dollars, and throttling risk appears — duration inflation is a cost and capacity event simultaneously. If memory is halved to $0.25$ GB but CPU allocation halves with it, CPU-bound duration roughly doubles, leaving GB-seconds unchanged while latency worsens; the naive saving is an illusion.

Edge cases beyond the familiar list include schedule triggers firing at-least-once around daylight-saving transitions, so a daily job needs an idempotency key derived from its intended date, not from invocation time. Ephemeral disk is a data-leak vector when a warm environment is reused across tenants and temporary files are not wiped between invocations. Function version aliases complicate rollback: shifting an alias is instant, but in-flight executions finish on the old version, so a bad deploy's tail persists for one maximum duration. Regional quotas are per-account, so a disaster-recovery failover into a second region can throttle immediately if concurrency limits were only raised in the primary region. Finally, recursive event wiring can be created accidentally through infrastructure-as-code refactors, and per-invocation billing makes the loop expensive before it is noticed.

Decision rules: if measured duty cycle $d$ stays above roughly $0.35$ for weeks, then move the workload to containers, because you are renting elasticity you do not use. If p99 latency SLOs cannot absorb cold starts and traffic is spiky, then buy provisioned concurrency only up to the reliably warm floor and let the burst tail pay cold-start cost. If a function needs more than a few hundred concurrent database connections, then insert a proxy or queue before scaling it, because the database, not the function tier, is the real concurrency limit. If execution regularly approaches the duration ceiling, then split the work behind a queue or durable workflow, because timeouts mid-side-effect create the hardest correctness bugs.

### Sources
- [AWS Lambda Developer Guide: Lambda concurrency](https://docs.aws.amazon.com/lambda/latest/dg/lambda-concurrency.html)
- [AWS Lambda Developer Guide: Lambda quotas](https://docs.aws.amazon.com/lambda/latest/dg/gettingstarted-limits.html)

## Cheat sheet

- Concurrency = λ × duration; quotas cap it; throttles are 429s.
- Cost = requests + GB-seconds; FaaS wins at low duty cycle (~<25%), loses at steady load.
- Cold start = provision + runtime + init; fix with provisioned concurrency/snapshots/small packages.
- Stateless, max ~15 min, small payloads — pass pointers, not blobs.
- Guardrails: reserved concurrency, billing alarms, idempotent handlers, DB connection proxy.
- Best fits: event glue, spiky APIs, scheduled jobs, per-file processing. Worst: steady compute, long streams, GPU inference.

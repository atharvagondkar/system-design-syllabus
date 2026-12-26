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

## Cheat sheet

- Concurrency = λ × duration; quotas cap it; throttles are 429s.
- Cost = requests + GB-seconds; FaaS wins at low duty cycle (~<25%), loses at steady load.
- Cold start = provision + runtime + init; fix with provisioned concurrency/snapshots/small packages.
- Stateless, max ~15 min, small payloads — pass pointers, not blobs.
- Guardrails: reserved concurrency, billing alarms, idempotent handlers, DB connection proxy.
- Best fits: event glue, spiky APIs, scheduled jobs, per-file processing. Worst: steady compute, long streams, GPU inference.

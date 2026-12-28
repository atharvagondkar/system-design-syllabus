---
title: Task queues and background job systems
group: 7 · Async & streaming
order: 145
---
# Task queues and background job systems

> 7.1 Queues & pub-sub · Priority P1

## Definition

A task queue (job system) accepts units of background work — send email, resize image, generate report, sync data — and executes them asynchronously on worker processes, with retries, scheduling, prioritisation and result tracking. Systems range from libraries (Celery, Sidekiq, BullMQ) backed by Redis/RabbitMQ, to managed services (SQS plus workers, Cloud Tasks), to durable workflow engines (Temporal) for multi-step jobs. Core concerns: at-least-once execution, idempotency, retry policy, concurrency control, and observability of queue depth and job latency.

## Intuition

Moving work off the request path buys latency and resilience: the user request returns after enqueueing, workers absorb spikes by queueing, and failures retry without user involvement. The cost is a new distributed system to operate — workers, broker, dead jobs, duplicate execution — and eventual rather than immediate completion, which product design must acknowledge ("your report will be emailed") instead of pretending synchrony.

## Diagram

```text
API --enqueue job--> Task queue --> Worker pool (scale on depth)
                          | retry w/ backoff, DLQ for poison jobs
                          v
                    Result store / webhook / status poll
Priorities, rate limits per tenant, idempotent job handlers.
```

## How it works / Formal theory

Anatomy: producers enqueue serialised job payloads (small, referencing IDs rather than embedding large data); broker stores them durably; workers pull with bounded concurrency, execute, ack on success; failures retry with exponential backoff and jitter up to a cap, then dead-letter. Scheduling adds delayed jobs; rate limiting protects downstream APIs; unique-job constraints dedupe enqueueing.

```
Retry policy: delay = min(cap, base * 2^attempt) + jitter; max attempts 3-10 by job type
Concurrency sizing: workers x concurrency vs downstream capacity (DB connections, API quotas)
Queue latency SLO: enqueue-to-start p95; depth alarm when drain time > target
Idempotency: job key / unique constraint; safe re-execution after worker crash mid-job
```

Long jobs need heartbeats/visibility extension; jobs with side effects need idempotency keys at targets. Payload versioning matters: workers must handle jobs enqueued by older code during deploys.

## Worked example (hypothetical)

Hypothetical: a SaaS product sends transactional email and generates PDF reports. Email jobs: 200/sec peak, 50 ms each, retry 5 times with backoff — 10 concurrent workers suffice, but provision 30 for spike absorption. PDF jobs: 5/sec, 20 s each, CPU-heavy — separate queue and worker pool (100 concurrency) so reports never starve email; mixing them would let a report backlog delay password-reset emails. A downstream email provider outage queues 200/sec × 600 s = 120,000 jobs; on recovery, workers drain at provider rate limit 500/sec while new jobs arrive at 200/sec, clearing backlog in ~400 s. Queue depth and oldest-job age alarms fire at 2 minutes of backlog, paging before users notice missing email.

## Comparisons & trade-offs

| Option | Strengths | Weaknesses | Fits |
| --- | --- | --- | --- |
| Celery/Sidekiq/BullMQ + Redis | Rich features, scheduling, priorities | Operate broker + workers; Redis durability care | Most application background jobs |
| SQS + workers | Managed, durable, scales | Fewer features (no native priorities/results) | AWS-native, simple jobs |
| Cloud Tasks | Managed HTTP dispatch, rate limits | GCP-bound, HTTP targets | GCP services |
| Temporal/workflow engine | Durable multi-step, timers, signals | Heavier model and operations | Long-running business processes |
| Cron + batch scripts | Simplest | No per-job retry/visibility | Periodic bulk work |

## Failure modes & traps

- Non-idempotent jobs double-executing after worker crashes or retries.
- One queue for latency-sensitive and bulk jobs; bulk backlog starves urgent work.
- Unbounded retries against a failing dependency, amplifying outage load.
- Large payloads in jobs instead of references; broker memory and serialisation costs explode.
- No dead-job visibility: failed jobs accumulate unnoticed until users complain.

## Interview follow-ups

**Q: Separate queues or priorities?** A: Separate queues/worker pools for hard isolation between job classes; priorities within a class for softer ordering.

**Q: Retry policy design?** A: Exponential backoff with jitter, attempt caps by error type, dead-letter with alarms; never retry non-transient errors.

**Q: Worker crashes mid-job?** A: Visibility timeout/ack semantics redeliver; idempotent job design makes re-execution safe.

**Q: When Temporal over a task queue?** A: Multi-step, long-running, human-in-the-loop or compensation-heavy processes needing durable state.

**Q: Scale workers safely?** A: Bound concurrency by downstream capacity (DB pool, API quotas), autoscale on queue depth/age.

Job payload and code versioning is a recurring production trap: jobs enqueued before a deploy execute on new code, and jobs enqueued by new code may execute on old workers during rolling deploys. Backward-compatible payloads, tolerant deserialisation and draining queues before incompatible changes prevent a class of deploy-time failures. Observability should trace jobs end to end — enqueue time, start time, duration, attempts, worker — with the same correlation IDs as the originating request, so 'where is my report?' is answerable from tooling rather than guesswork. Finally, load-test the queue system itself: broker throughput, worker autoscaling lag and downstream limits under backlog-drain conditions.

Capacity planning for task queues means modelling drain time after outages, not just steady-state throughput. If backlog accumulated during a one-hour downstream outage takes six hours to clear at safe drain rates, user-facing promises must reflect that or capacity must grow.

Dead-job handling needs an owner and a cadence: a daily review of dead jobs by type, alerting thresholds on dead-job rate, and tooling to inspect payloads and requeue after fixes. Without that loop, dead-letter queues become write-only archives and recurring job failures stay invisible until customer impact accumulates.

## Deep dive — derivations, edge cases and decision rules

Worker-pool sizing is Little's law applied per job class: required concurrency $C = \lambda \bar{t}$, arrival rate times mean execution time, divided by target utilisation $\rho$. The catch is that $\bar{t}$ hides variance — a class mixing 50 ms jobs with 60-second jobs has a mean that sizes the pool for neither, and head-of-line blocking means the long tail sets queue latency for everyone sharing the pool. Retry policy has its own arithmetic. If each attempt fails with probability $p$ and retries are unbounded, offered load multiplies by $1/(1-p)$; during a downstream outage $p \to 1$ and retries become a self-inflicted denial of service unless backoff stretches attempts over time. With exponential backoff base $b$ and cap $B$, the total retry window for $n$ attempts is $\sum_{i=0}^{n-1} \min(B, b \cdot 2^i)$, and that window — not the attempt count — should be matched to how long the dependency is plausibly down. Drain time after an outage is backlog divided by spare capacity:

$$
C = \frac{\lambda \, \bar{t}}{\rho}, \qquad
\text{retry load multiplier} = \frac{1}{1-p}, \qquad
T_{\text{drain}} = \frac{\text{backlog}}{\mu - \lambda}
$$

where $\mu$ is maximum service rate. Note $T_{\text{drain}}$ explodes as $\mu \to \lambda$: a pool sized exactly for steady state never catches up.

Second worked example (hypothetical): a data-export feature receives 40 jobs/minute, each running 3 minutes of CPU and writing to object storage. Concurrency needed is $40 \times 3 = 120$ worker slots at $\rho = 1$, so 170 slots at $\rho = 0.7$. Sensitivity is brutal in $\bar{t}$: if a new export format doubles runtime to 6 minutes, the same pool saturates, queue age grows at 20 jobs/minute, and within an hour the oldest job waits over 30 minutes. Now add failure: the storage endpoint errors for 20 minutes, $p \approx 1$, and 800 jobs accumulate. With backoff base 30 s doubling to a 10-minute cap over 8 attempts, attempts spread across roughly 45 minutes, so recovery does not face 800 simultaneous retries; without jitter, jobs enqueued in the same second retry in lockstep waves. If the pool can run 60 jobs/minute against 40 arriving, spare capacity is 20/minute and the 800-job backlog drains in 40 minutes — a number product should know before promising export SLAs. If instead exports shared a pool with 200 ms password-reset jobs, those resets would queue behind 3-minute exports, converting a bulk backlog into an authentication outage.

Edge cases: a worker killed mid-job after performing the side effect but before acking causes re-execution, so side effects need idempotency keys at the target system, not just job-level dedupe. Payloads referencing rows that are deleted before execution must fail cleanly as non-retryable, not retry to the cap. Rolling deploys mean old workers receive new payload versions and vice versa; tolerant deserialisation with defaulted fields is mandatory. Autoscaling on queue depth alone lags: by the time new workers boot, a short spike may be over, while a sustained backlog needs depth-plus-age signals. Cron-triggered bulk enqueueing (midnight reports for every tenant) creates a self-made thundering herd that jittered scheduling avoids.

Decision rules: split pools when job classes differ in p99 runtime by more than about $10\times$ or in latency SLO by more than $5\times$; use priorities only within a class. Size pools for $\rho \approx 0.6$–$0.75$ at peak so drain capacity exists, and cap concurrency by the tightest downstream limit (database connections, third-party rate limit) even if workers are idle. Set retry windows to cover plausible dependency outages — commonly 30 minutes to a few hours total — with full jitter, and stop retrying non-transient errors (validation, not-found) immediately. Budget retries to at most roughly 10–20% of a dependency's request capacity during incidents. Alert on oldest-job age against SLO, and page when projected drain time exceeds the SLO window, not when depth crosses an arbitrary count.

### Sources

- [Celery documentation](https://docs.celeryq.dev/en/stable/)
- [Temporal documentation](https://docs.temporal.io/)

## Cheat sheet

- Async execution: enqueue fast, workers absorb spikes, retries hide failures.
- Idempotent jobs, backoff+jitter retries, dead-letter with alarms.
- Separate queues per latency/resource class; bound concurrency by downstream limits.
- Monitor depth and oldest-job age, not just worker health.

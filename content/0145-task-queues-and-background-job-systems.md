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

## Cheat sheet

- Async execution: enqueue fast, workers absorb spikes, retries hide failures.
- Idempotent jobs, backoff+jitter retries, dead-letter with alarms.
- Separate queues per latency/resource class; bound concurrency by downstream limits.
- Monitor depth and oldest-job age, not just worker health.

---
title: Queue-based load levelling for spikes
group: 10 · Reliability & SRE
order: 213
---
# Queue-based load levelling for spikes

## Definition

Queue-based load levelling places a message queue between producers and consumers so traffic spikes are absorbed as backlog rather than overwhelming downstream capacity. Producers enqueue work at whatever rate it arrives; consumers process at their sustainable rate, scaling out if the backlog grows. The pattern trades latency for stability: during a spike, work waits instead of failing, and the system drains the queue after the peak. It suits deferrable work — image processing, emails, report generation, order fulfilment steps — and is dangerous for interactive requests where waiting in line is indistinguishable from being down.

## Intuition

A queue is a shock absorber: it converts a spike in arrival rate into a bump in waiting time, which for background work is a bargain. The honest accounting is that queues do not create capacity; they borrow time from the future, and the loan comes due as drain time. If average arrival exceeds average processing, the queue grows forever and levelling becomes delayed failure with extra storage costs. The design questions are how deep the buffer may grow, how old work may get before it is worthless, and who gets told.

## Diagram

```
[Spike arrivals] --> [Queue: load levelling] --> [Workers at DB-safe rate]
   backlog drains after spike; latency traded for survival
```

## How it works / Formal theory

Sizing follows arrival and service rates. If a spike delivers λ_in for duration T while consumers process μ, backlog grows by (λ_in − μ)T and drains afterwards at (μ − λ_normal). Autoscaling consumers on queue depth or oldest-message age shortens drain time, bounded by downstream capacity — scaling workers into a saturated database merely moves the queue. Visibility timeouts, acknowledgements, and dead-letter queues handle consumer failure and poison messages; idempotent consumers handle redelivery.

```
backlog_growth = (λ_spike − μ) × T_spike
drain_time = backlog / (μ − λ_normal)
oldest_message_age = the user-visible latency of queued work; alert on it
```

Backpressure and shedding complete the pattern: bounded queues with producer-side rejection or degradation when full, priority lanes so urgent work jumps routine backlog, TTLs discarding stale work (a password-reset email an hour late is worse than useless), and per-tenant fairness so one producer's flood does not starve others. Queue depth alone misleads — a million tiny messages may be minutes of work while a thousand huge ones are hours — so age of oldest message and estimated drain time are the operational signals.

Where the queue sits matters: at the edge it protects everything downstream but adds latency to all work; deeper, it protects only the bottleneck. Managed queues (SQS, Pub/Sub, Kafka as buffer) shift durability and scaling burden to the provider, with ordering and exactly-once caveats per system.

## Worked example

Hypothetical: a photo service normally receives 200 uploads/minute and processes each in 6 seconds with 30 workers — capacity 300/minute. A viral moment spikes arrivals to 3,000/minute for 10 minutes. Without a queue, upload requests time out and users retry, amplifying load. With levelling, backlog grows by (3,000−300)×10 = 27,000 jobs; autoscaling to 150 workers (1,500/minute, the database's limit) drains it in roughly 27,000/(1,500−200) ≈ 21 minutes. Users see 'processing' for up to half an hour instead of errors, and a priority lane keeps paid accounts under 5 minutes. The queue bought stability with latency, explicitly and measurably.

Queue topology choices shape failure behaviour: one shared queue simplifies operations but couples tenants and priorities, while per-tenant or per-priority queues isolate floods at the cost of more moving parts and potential starvation of small queues. Message size limits push large payloads to object storage with a pointer in the queue, keeping the buffer fast and cheap. Ordering requirements, where they exist, should be scoped per key rather than global, because global ordering serialises consumers and destroys the parallelism levelling depends on.

## Comparisons & trade-offs

| Option | Strengths | Costs / when it loses |
|---|---|---|
| Queue-based levelling | Absorbs spikes; consumers run at sustainable rate; natural retry point | Added latency; backlog management; stale-work handling needed |
| Synchronous processing + autoscale | Immediate results; simpler mental model | Spike hits downstream directly; scaling lag becomes errors |
| Rate limiting producers | Protects downstream firmly; predictable load | Rejects work users wanted done; retries may re-spike |
| Priority lanes + TTLs | Urgent work protected; worthless stale work discarded | Fairness tuning; starvation risk for low-priority lanes |

## Failure modes & traps

- Unbounded queue with arrival above service rate, converting an overload into ever-growing latency and storage until collapse.
- Alerting on queue depth instead of oldest-message age, missing that users experience waiting time, not message count.
- Autoscaling consumers past downstream capacity, moving the bottleneck into the database as a connection storm.
- Poison messages redelivered forever without a dead-letter queue, blocking or burning consumer capacity.
- No TTL or priority, so stale low-value work drains ahead of fresh urgent work after a spike.
- Queueing interactive requests where waiting equals failure, hiding overload until timeouts cascade.

## Interview follow-ups

**Q1. When is levelling the wrong pattern?** Interactive, latency-bound work and anywhere average arrival exceeds sustainable processing — the queue then only delays and disguises failure.

**Q2. What metric drives consumer scaling?** Oldest-message age and estimated drain time, capped by downstream capacity, rather than raw depth.

**Q3. How do you stop one tenant flooding the queue?** Per-tenant quotas or fair queueing, priority lanes with starvation guards, and producer-side rate limits.

**Q4. What happens to work that waits too long?** TTLs discard stale jobs, dead-letter queues quarantine poison messages, and producers get explicit rejection when the buffer is full.

## Cheat sheet

- backlog = (λ_spike − μ) × T; drain = backlog / (μ − λ_normal).
- Queues borrow time, not capacity; average arrival must stay below service rate.
- Alert and scale on oldest-message age / drain time, not depth alone.
- Bounded queues, priority lanes, TTLs, DLQs, idempotent consumers.
- Never queue interactive work where waiting equals failure.

---
title: Delayed/scheduled jobs at scale
group: 7 · Async & streaming
order: 146
---
# Delayed/scheduled jobs at scale

> 7.1 Queues & pub-sub · Priority P1

## Definition

Delayed and scheduled job systems execute work at a future time: one-off delays (send reminder in 24 hours, expire reservation in 15 minutes), recurring schedules (nightly billing, hourly sync), and timers inside workflows. Implementations: delay queues (SQS delay seconds up to 15 minutes, RabbitMQ delayed-message exchange), sorted-set schedulers (Redis ZSET scored by due time, polled by workers), database-backed schedulers (indexed due-time column), timing wheels, and managed schedulers (EventBridge Scheduler, Cloud Scheduler) plus workflow timers (Temporal).

## Intuition

The naive approaches break at scale: sleeping threads do not survive restarts, cron on one machine is a single point of failure and cannot handle millions of individual timers, and polling a database every second for due jobs wastes load while still missing precision. The design problem is storing vast numbers of future triggers durably, firing each approximately on time exactly once (effectively), and surviving scheduler crashes without losing or duplicating firings.

## Diagram

```text
Scheduler: timers in DB (run_at index) or Redis ZSET (score=due time)
  Worker claims due jobs atomically (SKIP LOCKED / Lua) --> execute
SQS delay queue: max 15 min only. Long delays: timer store + enqueue
at due time. Recurring: cron leader election, avoid double-fire.
```

## How it works / Formal theory

Redis ZSET pattern: `ZADD timers due_timestamp job_id`; workers poll `ZRANGEBYSCORE -inf now`, claim due jobs atomically (Lua script removing and enqueueing), execute. Database pattern: index on `run_at`, claim with `SELECT ... FOR UPDATE SKIP LOCKED`. Timing wheel: hashed buckets by expiry, O(1) insert/cancel, used in Kafka (purgatory), Netty and OS timers. Hierarchical wheels handle wide time ranges.

```
Scale maths (hypothetical): 100M pending timers, 1M due per hour
  Polling every 1 s with indexed due-time: cheap if index selective
  Claim contention: SKIP LOCKED / atomic Lua prevents double-fire
  Precision: poll interval 1 s -> firing jitter ~0-1 s; sub-second needs finer wheels
  Durability: timers in replicated store; scheduler stateless and horizontally scalable
```

Recurring schedules add cron-expression evaluation, timezone/DST handling, and missed-run policy (skip, catch up once, catch up all) after downtime.

## Worked example (hypothetical)

Hypothetical: a booking platform holds seat reservations for 15 minutes, 50,000 concurrent holds at peak, each needing an expiry job. SQS delay queues cap at 15 minutes ([AWS SQS queue docs](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/creating-sqs-standard-queues.html)) — exactly the hold duration, no margin, and no cancellation when the user pays early; the expiry job would fire and must check state before releasing (acceptable: make expiry idempotent and state-checked). A Redis ZSET scheduler stores 50,000 timers trivially, polls each second, claims due holds atomically; payment removes the timer. For 100M reminder timers across a year, a partitioned database table indexed by run_at with SKIP LOCKED claiming by a fleet of schedulers scales further, at polling cost. Precision requirement is seconds, not milliseconds — matching mechanism to precision avoids over-engineering.

## Comparisons & trade-offs

| Mechanism | Delay range | Cancellation | Scale | Precision |
| --- | --- | --- | --- | --- |
| SQS delay queue | ≤15 min | No | Managed, high | Seconds |
| Redis ZSET + pollers | Arbitrary | Yes (ZREM) | Millions of timers | Poll interval |
| DB table + SKIP LOCKED | Arbitrary | Yes | Very high, partitioned | Poll interval |
| Timing wheel | Arbitrary (hierarchical) | Yes | Very high, in-memory | Tick interval |
| Managed scheduler (EventBridge) | Cron/rate/one-off | Yes | Managed quotas | ~Minute |
| Temporal timers | Arbitrary | Yes, in workflow | Workflow scale | Seconds |

## Failure modes & traps

- Timers held in process memory, lost on deploy or crash.
- Double-firing when two scheduler instances claim the same due job without atomic claiming.
- Expiry jobs acting on stale state (releasing a paid reservation) instead of checking current state.
- Cron timezone/DST bugs firing jobs an hour off or twice.
- Polling storms: every scheduler instance scanning the full timer table every second.

## Interview follow-ups

**Q: Design 100M one-off timers.** A: Partitioned store indexed by due time, atomic claiming (SKIP LOCKED or Lua), stateless scheduler fleet, idempotent firing handlers.

**Q: Cancellation handling?** A: Remove from scheduler if cheap; otherwise fire-and-check-state, making handlers idempotent and state-aware.

**Q: Missed recurring runs after downtime?** A: Explicit policy per job: skip, run once, or catch up all — billing usually catches up, cache warming skips.

**Q: Precision requirements?** A: Match mechanism: minute-level managed schedulers, second-level polling, sub-second timing wheels.

**Q: Exactly-once firing?** A: Atomic claim plus idempotent handler gives effectively-once; pure exactly-once firing is not achievable.

Scheduler reliability patterns include running multiple scheduler instances with leader election or partitioned claiming so no single instance is critical, and persisting next-fire times for recurring jobs so restarts resume correctly. Clock discipline matters: schedulers should use monotonic time for intervals and wall time only for calendar schedules, with explicit timezone storage per schedule rather than server-local assumptions. Audit trails of firings — scheduled time, actual fire time, handler outcome — make 'did the billing job run?' answerable and expose systematic lateness before it becomes a correctness issue.

For recurring schedules, store the schedule definition and last/next fire times durably, and make firing claim the occurrence atomically. That combination prevents both missed runs after restarts and duplicate runs when scheduler instances overlap during deploys.

Timer firing storms deserve planning: millions of timers set for the same moment (midnight expiries, campaign launches) should be jittered or rate-limited at firing time so downstream systems are not overwhelmed by perfectly punctual scheduling. Precision is a budget to spend where it matters.

## Cheat sheet

- Durable timer store + atomic claiming + idempotent, state-checking handlers.
- Redis ZSET or DB SKIP LOCKED for arbitrary delays; SQS delay ≤15 min.
- Timing wheels for high-scale in-memory timers; managed schedulers for cron.
- Define missed-run and timezone policy for recurring jobs.

---
title: Priority queues and fairness/starvation
group: 7 · Async & streaming
order: 147
---
# Priority queues and fairness/starvation

> 7.1 Queues & pub-sub · Priority P2

## Definition

Priority queues order work by importance so urgent jobs execute before bulk work; fairness mechanisms prevent low-priority or heavy tenants from starving or monopolising shared capacity. Techniques: strict priority (always highest first), weighted fair queueing (proportional shares), aging (priority increases with waiting time), token buckets per tenant, and separate queues/pools per class. Starvation — low-priority work never running under sustained high-priority load — is the central failure to design against.

## Intuition

Strict priority is a promise that can become a lie: if urgent work arrives continuously, everything else waits forever, and "low priority" quietly becomes "never". Real systems need bounded unfairness: urgent work jumps the queue, but every job eventually runs, and no single tenant can consume the whole fleet. Aging and weighted shares convert priority from an absolute ranking into a controlled bias, which is what operators actually want.

## Diagram

```text
High priority queue ----> Worker (served first, bounded share)
Normal queue ---------> Worker
Low priority queue ---> Worker (aging: priority rises with wait)
Strict priority starves low; weighted fair queueing + aging prevents it.
Per-tenant fairness: one tenant's flood must not starve others.
```

## How it works / Formal theory

Strict priority: multiple queues, drain highest non-empty first; simple, starvation-prone. Weighted fair queueing: virtual finish times or deficit round robin allocate service proportional to weights (e.g. 70/20/10 across classes) while remaining work-conserving — idle class capacity is used by others. Aging: effective priority = base priority + wait_time × aging_rate, guaranteeing eventual promotion. Per-tenant fairness: token bucket or concurrency caps per tenant, fair-share scheduling across tenants (dominant resource fairness in multi-resource cases).

```
Aging guarantee: job with base priority p, aging rate a, max priority P
  reaches top within (P - p) / a time units -> bounded wait
WFQ share: class i gets weight_i / sum(weights) of capacity when all backlogged
Utilisation warning: at sustained utilisation near 100%, any priority scheme
  produces unbounded queues somewhere; admission control/shedding required
```

Priority inversion — low-priority job holding a resource (lock, connection) that high-priority work needs — requires priority inheritance or resource partitioning, familiar from OS scheduling.

## Worked example (hypothetical)

Hypothetical: a notification platform, capacity 10,000 messages/sec. Classes: transactional (password resets) 1,000/sec, product alerts 4,000/sec, marketing 8,000/sec offered. Strict priority: transactional and alerts consume 5,000/sec, marketing gets remaining 5,000/sec and its backlog grows 3,000/sec indefinitely — marketing effectively starves during campaigns. Weighted shares 50/30/20 with work conservation: when all backlogged, transactional gets 5,000/sec capacity (more than its 1,000 demand, surplus flows down), alerts 3,000, marketing 2,000 guaranteed — marketing drains slowly but predictably, and campaign senders can be told a completion time. Add aging within marketing so no campaign waits beyond a bounded window, and per-tenant token buckets so one sender cannot fill the marketing class alone.

## Comparisons & trade-offs

| Scheme | Urgent latency | Starvation risk | Fairness | Complexity |
| --- | --- | --- | --- | --- |
| Strict priority | Best | High under load | None | Low |
| Weighted fair queueing | Good | Bounded shares | Proportional | Medium |
| Aging | Good | Bounded wait | Time-based | Low–medium |
| Separate pools | Isolated | Pool-local | Hard partitioning | Capacity waste |
| Per-tenant token buckets | Tenant-bounded | Low | Per-tenant caps | Medium |

## Failure modes & traps

- Strict priority with sustained high-priority load starving everything else indefinitely.
- Priority inflation: every team marks jobs urgent until priority means nothing; govern with quotas.
- Utilisation near 100% making queueing delay explode regardless of scheme (Little's law, queueing theory).
- Priority inversion via shared locks/connections held by low-priority work.
- Fairness defined per job instead of per tenant, letting one tenant flood with many small jobs.

## Interview follow-ups

**Q: Prevent starvation with strict priorities?** A: Aging, minimum guaranteed shares, or maximum wait-time promotion to top class.

**Q: WFQ vs strict priority?** A: WFQ bounds each class's share while staying work-conserving; strict priority optimises urgent latency at starvation risk.

**Q: Multi-tenant fairness mechanism?** A: Per-tenant token buckets/concurrency caps plus fair-share scheduling across tenants.

**Q: When separate pools instead?** A: Hard isolation needs (latency-critical vs bulk) where shared-queue interference is unacceptable despite capacity waste.

**Q: Priority inversion in job systems?** A: Low-priority job holds DB connections/locks blocking urgent work; partition resources or apply inheritance/timeouts.

Measurement closes the loop: per-class queue wait percentiles, per-tenant throughput shares, and oldest-job age per class reveal whether the scheduling policy delivers its intended bias. Policies should be reviewed against product promises — if marketing campaigns are sold with completion windows, the guaranteed share must mathematically support those windows at peak transactional load. Admission control complements scheduling: rejecting or deferring low-priority submissions at enqueue time, with honest feedback to submitters, beats accepting work into a queue where it will miss its deadline silently.

Priority schemes also need protection against gaming through job splitting: a tenant submitting many small jobs should receive the same aggregate share as one submitting few large jobs, which is why fairness accounting belongs at tenant level with resource-weighted costs.

Load shedding complements scheduling at overload: when queues exceed latency budgets, reject or degrade low-priority submissions explicitly rather than letting every class miss its target. Shedding decisions, like priority assignments, need product agreement in advance — which work is dropped first is a business decision, not an infrastructure improvisation.

## Cheat sheet

- Strict priority starves; aging and weighted shares bound unfairness.
- WFQ: proportional capacity when backlogged, work-conserving otherwise.
- Govern priority assignment with quotas; fairness per tenant, not per job.
- Near-100% utilisation defeats every scheme — add capacity or shed load.

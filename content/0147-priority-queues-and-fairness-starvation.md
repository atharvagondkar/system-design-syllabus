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

## Deep dive — derivations, edge cases and decision rules

Non-preemptive priority queueing has a classical result, Cobham's formula, that quantifies exactly how strict priority redistributes waiting. For classes ordered by priority with utilisations $\rho_i$ and cumulative utilisation $\sigma_k = \sum_{i \le k} \rho_i$, mean waiting time for class $k$ in an M/G/1 queue is

$$
E[W_k] \;=\; \frac{\sum_i \lambda_i E[S_i^2] / 2}{(1 - \sigma_{k-1})(1 - \sigma_k)}
$$

The denominator is the lesson: as cumulative utilisation of higher classes $\sigma_{k-1}$ approaches 1, waiting for class $k$ diverges even if total utilisation is moderate, and the numerator shows that service-time variance $E[S^2]$ — a few very long jobs — inflates everyone's wait. Weighted fair queueing instead bounds each class's service lag relative to a fluid ideal: with virtual finish tags $F = \max(v(t), F_{\text{prev}}) + \ell / w$ for job length $\ell$ and weight $w$, a backlogged class is guaranteed its weight share over any window longer than a job transmission time. Aging gives a different bound: a job promoted at rate $a$ priority units/sec reaches the top class within $(P_{\max} - p_0)/a$, converting starvation-freedom into a tunable deadline. Per-tenant fairness needs accounting in resource-seconds, not job count, or splitting one large job into many small ones games the share.

Second worked example (hypothetical): a CI system has 200 runners; pull-request builds arrive at 30/minute averaging 4 minutes ($\rho = 0.6$ of capacity), main-branch builds 5/minute averaging 6 minutes ($\rho = 0.15$), and nightly/full-matrix builds are effectively infinite backlog. Under strict priority with PR first, main builds see $\sigma_{k-1} = 0.6$, inflating their wait by $1/(1-0.6) = 2.5\times$ versus FIFO, while nightly builds get only the residual $1 - 0.75 = 25\%$ of runners — 50 runner-equivalents — and finish whenever they finish. Sensitivity: if PR load grows to $\rho = 0.85$ during a release freeze, main-branch wait inflation becomes $1/(0.15) \approx 6.7\times$ and nightly share collapses to zero; the system is not overloaded in total, yet two classes are effectively starved. Weighted shares of 60/25/15 with work conservation guarantee nightly builds 30 runners even at peak PR load, at the cost of PR builds queueing slightly during bursts — a trade the organisation can price explicitly. Adding aging that promotes any build waiting over 45 minutes to PR class bounds worst-case wait regardless of weights.

Edge cases: consumer prefetch silently defeats priority — jobs already delivered to a worker's local buffer cannot be reordered, so large prefetch turns a priority queue into FIFO batches. Priority inversion appears when a low-priority job holds a scarce resource (a licence seat, a database connection, a GPU) that urgent jobs need; the fix is resource partitioning or preemption, not more priority levels. Priority inflation is a governance failure: if marking urgent is free, everything becomes urgent and the classes collapse to FIFO with extra steps. Job-size variance interacts with fairness: one 2-hour job in a weighted scheme can monopolise a worker far beyond its class share unless jobs are chunked or preemptible. Finally, fairness per tenant conflicts with priority per job — a tenant's urgent job may deserve to jump its own queue but not another tenant's guaranteed share; two-level scheduling (fair across tenants, priority within) resolves this.

Decision rules: cap the highest class's guaranteed share at roughly 50–70% of capacity so lower classes retain a mathematically real share, and require quota or budget approval to submit into the top class. Set an aging deadline per class — promote after a maximum wait such as 2–4$\times$ the class latency SLO — so starvation is bounded by construction. Keep total utilisation below about 0.85 sustained; beyond that, queueing delay grows nonlinearly in every scheme and admission control or load shedding must reject low-priority work explicitly. Keep prefetch at 1–few for priority queues, account fairness in resource-seconds per tenant, and alert on oldest-job age per class: if it grows while utilisation is below 1, the scheduling policy, not capacity, is the bug.

### Sources

- [RabbitMQ priority queues documentation](https://www.rabbitmq.com/docs/priority)
- [Kubernetes pod priority and preemption](https://kubernetes.io/docs/concepts/scheduling-eviction/pod-priority-preemption/)

## Cheat sheet

- Strict priority starves; aging and weighted shares bound unfairness.
- WFQ: proportional capacity when backlogged, work-conserving otherwise.
- Govern priority assignment with quotas; fairness per tenant, not per job.
- Near-100% utilisation defeats every scheme — add capacity or shed load.

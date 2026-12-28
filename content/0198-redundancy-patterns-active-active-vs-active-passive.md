---
title: Redundancy patterns: active-active vs active-passive
group: 10 · Reliability & SRE
order: 198
---
# Redundancy patterns: active-active vs active-passive

## Definition

Redundancy patterns describe how duplicate capacity is arranged so a failure does not become an outage. In active-passive, one instance or region serves traffic while a standby waits to take over; in active-active, multiple instances or regions serve traffic simultaneously, each able to absorb the others' load. The choice governs failover time, data-consistency difficulty, cost, and how often the failover path is exercised. Redundancy is not a binary virtue: idle standby capacity is wasted money until the day it is the only thing between users and downtime.

## Intuition

Active-passive is a spare tyre: cheap, simple, and you discover whether it holds air only when you need it at midnight. Active-active is driving on two engines: failure is a non-event because the surviving side already carries real traffic every day, but now both engines must agree on state, and split-brain replaces failover as the nightmare. The deeper truth is that untested redundancy is a hypothesis, and active-active's real advantage is that it tests itself continuously.

## Diagram

```
Active-passive: [Region A: serving] --replicate--> [Region B: standby]
Active-active:  [Region A: serving] <--sync/async--> [Region B: serving]
                each <=50% peak if one must absorb all traffic
```

## How it works / Formal theory

Active-passive variants differ by standby warmth: cold (provision on failure, minutes to hours), warm (running but not serving, data replicated, minutes), hot (fully synced, seconds). Failover requires detection, promotion, and traffic redirection via DNS, load balancer, or client retry, each adding latency and failure modes. Data replication to the standby is usually asynchronous, so promotion risks losing the last seconds of writes unless synchronous replication's latency cost is paid on every write.

Active-active requires every site to accept writes or to partition writes by key/region so conflicts are rare, plus conflict resolution (last-writer-wins, CRDTs, or single-writer-per-entity routing) when the same data changes in two places. Capacity planning must hold headroom: if two regions each run at 70% and one dies, the survivor faces 140% load and joins it. N+1 or per-region utilisation caps (for two regions, ≤50% each at peak if full absorption is required) are the honest maths.

```
survivor_load = total_load / (regions − 1)   must stay < safe utilisation
RTO = detection + promotion + traffic shift
RPO = replication lag at failure (async) or 0 (sync, at latency cost)
```

Stateless tiers go active-active trivially behind a load balancer; state is where the pattern earns its difficulty. Many real systems are hybrids: active-active for reads and stateless services, active-passive for the primary database, per-region active-active with data residency pinning users to a home region.

## Worked example

Hypothetical: a payments API runs active-passive across two regions with a warm standby and 5-second asynchronous replication lag. A region failure gives RTO of about 3 minutes (detection 30 s, promotion 60 s, DNS shift 90 s) and RPO up to 5 seconds of transactions, which must be reconciled against payment records. Moving to active-active removes the promotion step and cuts RTO to the traffic-shift time, but each region must now run at ≤50% peak utilisation to absorb the other, roughly doubling provisioned capacity, and concurrent writes to the same account from both regions need a conflict rule. The bill and the consistency model, not the diagram, decide.

## Comparisons & trade-offs

| Option | Strengths | Costs / when it loses |
|---|---|---|
| Active-passive (warm standby) | Simple consistency, one writer, cheaper than full duplication | Failover path rarely exercised; RTO minutes; standby capacity idle |
| Active-active multi-region | Failure is a traffic shift, not a promotion; capacity used daily | Write conflicts, split-brain risk, headroom doubles cost |
| Active-active single region, multi-AZ | Protects against AZ/instance failure with low latency | Region failure still an outage; correlated regional events unhandled |
| Cold standby / pilot light | Cheapest insurance; minimal idle spend | RTO tens of minutes to hours; restore path must be rehearsed |

## Failure modes & traps

- Standby that has never taken production traffic, failing on stale config, missing secrets, or undersized capacity during its first real failover.
- Active-active capacity planned at high utilisation in every region, so losing one overloads and cascades into the survivors.
- Asynchronous replication lag ignored in the RPO promise, discovering after promotion that the last seconds of writes are simply gone.
- Split-brain: a network partition makes both sides believe they are primary and accept conflicting writes that must later be merged by hand.
- DNS-based failover with long TTLs, so clients keep resolving to the dead region long after promotion succeeded.
- Redundant instances sharing one dependency — same database, same config service, same deploy pipeline — so the redundancy is theatrical.

## Interview follow-ups

**Q1. When is active-passive the right choice?** When single-writer consistency matters, RTO of minutes is acceptable, and cost forbids idle headroom — provided failover is drilled regularly.

**Q2. What does active-active really cost?** Headroom to absorb a peer's load, conflict resolution for concurrent writes, and operational maturity to run split-brain-safe coordination.

**Q3. How do you keep a standby honest?** Scheduled failover drills in production or game days, synthetic traffic through the standby path, and config/data parity checks with alerts on drift.

**Q4. Stateless tier: which pattern?** Active-active almost always; without state there is no conflict problem, only load balancing and health checking.

## Deep dive — derivations, edge cases and decision rules

The capacity arithmetic of active-active is unforgiving and worth deriving rather than asserting. With $N$ regions sharing load evenly and a requirement to survive losing one, each region must run at utilisation at most $(N-1)/N$ of its safe capacity, so provisioned capacity is $N/(N-1)$ times the load: double for two regions, 1.5 times for three, 1.25 for four. That is why two-region active-active feels expensive and three-region designs appear once traffic justifies them. Availability gains also have diminishing returns: if a region fails independently with probability $p$ over some interval, all $N$ failing is $p^N$, but correlated failures — a bad global deploy, a shared control plane, a DNS fault — add a floor term $p_{corr}$ that no region count reduces. Expected downtime is therefore dominated by common-mode failures once $p^N$ falls below $p_{corr}$, and engineering effort should shift from more regions to decorrelation: staggered deploys, independent config paths, and cell-based isolation.

$$
u_{max} = \frac{N-1}{N}, \qquad
capacity\ factor = \frac{N}{N-1}, \qquad
P(\text{outage}) \approx p^N + p_{corr}
$$

Active-passive has its own equation: expected annual downtime contribution is failure rate times RTO, plus the probability the standby fails to promote times the much longer manual recovery. A standby with 90% promotion success converts one failure in ten into an extended outage, which can dominate the average. This is the quantitative case for drills: raising promotion success from 0.9 to 0.99 cuts that tail term tenfold, often cheaper than buying active-active.

**Second hypothetical example.** Hypothetical: a media API peaks at 60,000 requests/s. Two-region active-active needs each region able to carry 60,000/s alone, so 120,000/s provisioned and 50% peak utilisation each. Three regions each carry 20,000/s normally and must absorb 30,000/s after losing one, so 90,000/s provisioned at 67% normal utilisation — 25% less capacity than the two-region design for the same survivability. Sensitivity: if peak traffic doubles to 120,000/s, both designs scale linearly, but the three-region saving doubles in absolute terms. If instead the requirement relaxes to surviving a region loss with graceful degradation shedding 30% of traffic, two regions need only 42,000/s each, and the cost argument for active-active weakens considerably. The choice hinges on whether full fidelity during failure is a requirement or a preference.

Additional edge cases: data-residency rules pinning users to regions, so surviving capacity exists but cannot legally serve the displaced users; write conflicts that are rare per entity but certain in aggregate at scale; clock skew breaking last-writer-wins ordering; a region that is up but degraded, attracting traffic it serves badly because health checks only test liveness; and failback, the forgotten half of failover, where returning traffic to a repaired region replays accumulated divergence. Cost accounting also hides egress fees for cross-region replication, which can exceed compute savings. Finally, active-active across regions with 80 ms round trips makes synchronous anything — locks, quorum writes, cache invalidation — visibly slower for every user, every day, to insure against rare failures.

Decision rules: if RTO of minutes and single-writer consistency are acceptable, then choose active-passive with drilled promotion, because it is cheaper and simpler. If failure must be a non-event and writes partition cleanly by user or region, then choose active-active, because conflict risk is contained by design. If two-region headroom cost dominates, then evaluate three regions, because the capacity factor falls from 2 to 1.5. If correlated failure probability exceeds $p^N$, then invest in deploy staggering and isolation before more regions, because extra regions do not reduce the floor. If the standby has not promoted in production recently, then treat its availability contribution as unproven, because untested redundancy is a hypothesis.

### Sources

- [AWS Well-Architected reliability pillar](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/welcome.html)
- [Microsoft Azure resiliency overview](https://learn.microsoft.com/en-us/azure/architecture/framework/resiliency/overview)

## Cheat sheet

- Active-passive: one writer, failover = detect + promote + shift; RPO = replication lag.
- Active-active: no promotion, but write conflicts and split-brain must be designed for.
- Two-region active-active needs ≤50% peak utilisation per region for full absorption.
- Warm/hot/cold standby trades idle cost against RTO (seconds/minutes/hours).
- Untested failover is a hypothesis; drill it or run active-active.

---
title: Failure-drill routine for any design
group: 16 · Case playbooks & pattern recognition
order: 316
---
# Failure-drill routine for any design

## Definition
The failure drill is a routine applied to any design: enumerate components, kill each one on paper, and state blast radius, user-visible effect, detection signal, and recovery path. It covers node loss, zone/region loss, dependency outage, bad deploy, data corruption, and overload — because production failures are usually partial and correlated, not clean total outages. The output is a table of failure → impact → mitigation, plus the handful of mitigations worth building before launch.

## Intuition
Systems do not fail like light switches; they fail like weather — degraded, regional, and at peak traffic. A dependency that times out slowly is worse than one that refuses connections, because threads pile up waiting. The drill's value is discovering, while it is still cheap, which single component's death takes everything with it, and which "redundant" pair shares a hidden common cause.

## Diagram

```
[Each component] --kill on paper--> [Blast radius + user effect]
                                          |
                                          v
                              [Detection + recovery path]
```

## How it works / Formal theory
For each component ask five questions: What if it dies? What if it is slow? What if it returns wrong data? What if it is overloaded? What if its replacement is also broken (bad deploy, corrupted backup)? Then map mitigations from a standard kit: redundancy across failure domains (AZs, regions), health checks with draining, timeouts with deadlines propagated end-to-end, retries with exponential backoff and jitter (bounded, idempotent operations only), circuit breakers, bulkheads (isolated thread/connection pools), load shedding and admission control, queues to absorb bursts, graceful degradation (serve stale cache, disable non-core features), and tested backups with point-in-time recovery.

Quantify with availability arithmetic:

```
serial dependencies: A = A1 × A2 × ... (five 99.9% deps ≈ 99.5%)
parallel redundancy: A = 1 - (1-A1)(1-A2)
error budget: 99.9% SLO = ~43 min/month downtime allowed
retry amplification: 3 retries at 3 layers = (1+3)^3 = up to 64x load on a struggling dependency
```

Recovery objectives complete the picture: RTO (time to restore service) and RPO (data loss window), per failure class. A region loss with 15-minute RPO and 1-hour RTO is a different architecture — and bill — from active-active with near-zero both. Drills also cover human failure: bad config push, expired certificate, quota exhaustion, and the runbook/rollback path for each. Game days and chaos experiments validate the paper drill, starting in staging and low-traffic windows.

## Worked example
Hypothetical checkout service drill: payment provider outage → circuit breaker opens, checkout queues orders as "payment pending" with idempotent retry, banner shown; no duplicate charges because idempotency keys deduplicate replays. Primary database AZ loss → automatic failover to synchronous standby, 30-60 s write unavailability, reads continue from replicas; RPO ≈ 0 for committed transactions. Cache cluster loss → traffic falls through to database at 20× normal read load; mitigation is request coalescing, stale-while-revalidate, and load shedding of non-core reads, rehearsed because cache loss is a self-inflicted DDoS. Bad deploy → canary metrics halt rollout at 5%, rollback is one config flip. Each row has detection (alert), impact, and owner.

Dependency mapping deserves the same rigour as component listing: transitive dependencies, shared identity and config services, and third-party quotas frequently hide the true blast radius, so the drill traces call graphs and shared infrastructure rather than trusting architecture diagrams alone.

## Comparisons & trade-offs
| Failure | Blast radius control | User experience | Key mechanism |
|---|---|---|---|
| Single node | LB health check, drain | invisible | redundancy, statelessness |
| AZ loss | multi-AZ placement | brief blip | synchronous standby, quorum |
| Region loss | multi-region, DNS failover | minutes, possible data lag | async replication, RTO/RPO choice |
| Slow dependency | timeouts, bulkheads | degraded feature | deadlines, circuit breaker |
| Overload/spike | admission control | shed low-priority work | queues, rate limits, autoscale |
| Bad deploy/config | canary, feature flags | subset affected briefly | automated rollback |
| Data corruption | backups, PITR, audit log | restore to point in time | immutable backups, tested restores |
| Third-party outage | fallback provider, queue | queued/degraded mode | idempotent retry, contracts |

## Failure modes & traps
Retries without backoff/jitter or at multiple layers amplifying load onto a dying dependency. Timeouts longer than the caller's deadline, so work continues for nobody. Failover that has never been tested — the standby is misconfigured, the DNS TTL is an hour, the backup does not restore. Correlated redundancy: replicas in one AZ, "independent" services sharing one database or one config push. Degradation modes that silently corrupt data instead of refusing work. Alerting on causes nobody can act on while user-visible SLO burn goes unpaged.

## Interview follow-ups
**Q: Database primary dies at peak — walk me through it.** A: Detection, failover mechanics, write unavailability window, in-flight transaction handling, replication lag on promotion, client retry behaviour.
**Q: Dependency latency triples but never errors?** A: Deadlines, bulkheads, circuit breaker on latency, shed optional calls, serve cached/stale where acceptable.
**Q: How do you choose RTO/RPO?** A: From business cost of downtime and data loss per failure class; price active-active against pilot-light honestly.
**Q: Retry policy?** A: Idempotent only, exponential backoff with jitter, bounded attempts, retry budget, one layer owns retries.
**Q: Prove backups work?** A: Scheduled restore drills into isolated environments with integrity checks; an untested backup is a hope.

## Deep dive — derivations, edge cases and decision rules

A paper drill becomes engineering when each row carries a recovery-time budget rather than an adjective such as "brief". For a queued subsystem, let $B$ be messages accumulated during an outage, $\mu$ the healthy drain rate, and $\lambda$ the continuing arrival rate. Backlog clears only when spare capacity exists:

$$\text{recovery time}=\frac{B}{\mu-\lambda}\qquad(\mu>\lambda)$$

The denominator explains why a service running at $95\%$ utilisation recovers painfully: only $5\%$ of capacity attacks the backlog, so a ten-minute interruption can create hours of staleness. Detection and failover add serially, $T_{user}=T_{detect}+T_{promote}+T_{drain}$, whereas parallel mitigations help only if they do not contend for the same database, quota, or operator. Availability has the same serial trap. If request success needs a gateway, authorisation, inventory, and payment path with availabilities $a_i$, then $A=\prod a_i$ before retries; retries raise apparent success while multiplying downstream attempts, so the drill must budget both outcomes separately.

Consider a different hypothetical: a railway disruption-alert service normally sends $18{,}000$ messages per minute, can dispatch $30{,}000$ per minute, and loses its primary region for $12$ minutes. Arrivals held at the edge create $B=216{,}000$ messages. After failover, spare capacity is $12{,}000$ per minute, giving an $18$-minute drain and a last alert roughly $30$ minutes old. If a storm simultaneously doubles arrivals to $36{,}000$ per minute, $\mu-\lambda$ turns negative and the queue never recovers without shedding, extra capacity, or expiring obsolete alerts. Sensitivity is sharp near saturation: raising dispatch capacity by only $20\%$, to $36{,}000$, halves drain time at normal arrivals; dropping stale messages older than five minutes could instead discard most of the backlog because a departed train's platform change has negative value. The correct mitigation therefore depends on message half-life, not merely queue depth.

Edge cases hide in "successful" failover. A standby promoted with $90$ seconds of replication lag may resurrect cancelled alerts; clients retrying with fresh identifiers defeat deduplication; DNS clients ignore short TTLs; and a control plane needed to change traffic may be inside the failed region. Clock disagreement can make leases appear valid on both sides, while a backup restored into production can reintroduce deleted accounts or revoked tokens. Partial dependency failure is nastier still: authorisation returning in $8$ seconds rather than erroring consumes worker pools, so timeouts must be shorter than the caller's remaining deadline and bulkheads must reserve capacity for cancellation and health traffic.

Decision rules follow from the arithmetic. If $\lambda/\mu>0.8$ for a queue whose contents age badly, then provision burst headroom or pre-authorise expiry-based shedding before launch. If failover can replay side effects, then require idempotency keys and a replay window longer than maximum client retry time. If two replicas share config, identity, or a single operator action, then classify them as one failure domain regardless of their zones. If recovery requires a human to edit DNS, keys, or quotas, then count that person's response time inside RTO and rehearse it out of hours. If restored data can violate deletions or payments, then restore into quarantine and reconcile before reopening writes.

A useful drill artefact is a recovery budget table with one row per failure class and columns for detection, decision, traffic shift, data reconciliation, and backlog drain. Assign each column an owner and a measured time from the last exercise; unmeasured entries get a pessimistic placeholder rather than zero. For the alert service, suppose detection takes $90$ seconds, promotion $4$ minutes, and client reconnects add $2$ minutes of jittered delay. Those $7.5$ minutes precede the $18$-minute drain calculated earlier, so user-visible recovery is closer to $26$ minutes than to the database failover time quoted in isolation. Sensitivity analysis should vary two inputs together, because outages correlate with load: a region loss during the morning peak combines larger $B$ with larger $\lambda$, squeezing $\mu-\lambda$ from both sides. Record also what must never happen during recovery, such as duplicate payment capture or resurrection of deleted data, and make those invariants automated checks. A drill that ends with "failover worked" but no invariant evidence has tested plumbing, not safety.

### Sources
- [AWS reliability pillar](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/welcome.html)
- [Google SRE workbook](https://sre.google/workbook/table-of-contents/)

## Cheat sheet
- Kill each component on paper: dies / slow / wrong / overloaded / bad replacement.
- Serial availability multiplies; five 99.9% deps ≈ 99.5% system.
- Timeouts + deadlines, jittered bounded retries, breakers, bulkheads, shedding.
- RTO/RPO per failure class drive multi-region cost.
- Test failover and restores; untested redundancy is decoration.

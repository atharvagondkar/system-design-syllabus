---
title: Failure-mode narration: what happens when X dies
group: 1 · Interview method & communication
order: 15
---
# Failure-mode narration: what happens when X dies

> 1.3 Architecture narration & deep dives · Priority P0

## Definition

Failure-mode narration walks specific failures — a process, node, availability zone, region, dependency, or bad deploy — through the design, stating detection, failover mechanism, data-loss window (RPO), recovery time (RTO), and user-visible impact. It replaces the claim "the system is highly available" with a checkable story per failure class.

## Intuition

Components fail routinely at scale: with thousands of nodes, daily hardware failures are normal, and AZ or dependency outages are yearly certainties. A design's real availability is determined by its failure behaviour, not its steady state. Interviewers probe this because it separates candidates who have been paged from those who have only drawn diagrams — and because redundancy without failover semantics (replicas nobody promotes, backups nobody restored) is decoration.

## Diagram

```text
Client --> LB --> App instance X  --dies--> LB ejects X
                     |                         traffic -> survivors
                     v
                  DB primary --dies--> replica promoted (fencing!)
                     |
                     v
                  Cache --dies--> DB absorbs miss storm?
For each box: detect -> fail over -> data loss? -> user impact?
```

## How it works / Formal theory

For each failure, answer five questions:

```text
1. Detection:  health checks, heartbeat timeout, error-rate alert (how fast?)
2. Blast radius: which users/requests affected, what fraction?
3. Failover:   automatic or manual, promotion mechanism, split-brain guard
4. Data impact: RPO (loss window), in-flight request fate, duplicate risk
5. Recovery:   RTO, backfill/re-replication load, thundering herd on return
```

Failure classes in widening scope:

```text
process crash     -> restart, LB ejects instance; seconds; no data loss if stateless
node loss         -> replicas absorb; re-replication traffic; capacity dip
AZ loss           -> multi-AZ quorum survives; capacity -1/3; failover minutes
region loss       -> DNS/traffic shift; async replication lag = RPO; RTO minutes-hours
dependency outage -> timeouts, circuit breaker, degraded mode, queue buffering
bad deploy/config -> canary, automatic rollback, feature flag kill switch
data corruption   -> backups, point-in-time restore, immutable event log replay
```

Availability arithmetic disciplines the story: three serial dependencies at 99.9% each give 99.7% composite. Redundancy in parallel helps only if failover is automatic and tested:

```text
A_parallel = 1 - (1-A1)(1-A2)   two independent 99.9% -> 99.9999% idealised
(correlation — shared AZ, shared deploy, shared config — destroys independence)
```

Timeouts, retries with backoff+jitter, circuit breakers and bulkheads (isolated thread/connection pools per dependency) are the mechanisms that keep one failure from cascading into total outage via retry storms and pool exhaustion.

## Worked example (hypothetical)

Hypothetical order service: stateless app tier across 3 AZs, primary DB with synchronous standby in a second AZ and async replica in another region, queue for fulfilment.

- **App node dies**: LB health check ejects in ~10 s; in-flight requests retry idempotently; no user impact beyond a blip.
- **Primary DB dies**: standby promoted automatically (target <60 s); synchronous replication means RPO ≈ 0 for committed orders; writes pause during promotion, reads continue from replicas; app tier queues or returns retryable 503s.
- **AZ loss**: quorum and capacity survive on 2 AZs if provisioned at ≤66% peak utilisation across three; failover as above.
- **Region loss**: traffic shifts via DNS to secondary region; async lag (hypothetical ~5 s) is the data-loss window; orders in that window need reconciliation; RTO ~15 min including cache warm-up.
- **Payment provider down**: circuit breaker opens after error threshold; orders accepted as "pending payment" with queued retries, or checkout degrades with a clear message — a product decision stated aloud.

```text
detect (health/heartbeat) -> isolate (LB eject / breaker)
-> failover (promote / shift traffic) -> recover (re-replicate, backfill)
-> verify (error budget, data reconciliation)
```

## Comparisons & trade-offs

| Strategy | RPO | RTO | Cost |
|---|---|---|---|
| Backups only | Hours | Hours | Lowest |
| Async replica, manual promote | Seconds–minutes | Minutes–hours | Moderate |
| Sync standby, auto failover | ~0 | Seconds–minute | Write latency, complexity |
| Multi-region active-active | ~0–seconds | Seconds | Highest; conflict handling |

## Failure modes & traps

- **Replicas without promotion**: data copied but nobody can serve writes; failover untested equals failover absent.
- **Retry storms**: every client retrying a dead dependency multiplies load; backoff, jitter, budgets and breakers required.
- **Split-brain**: two primaries accepting writes during partition; fencing/quorum must prevent it.
- **Correlated redundancy**: replicas in one AZ, or one bad deploy to all — independence is the assumption to defend.
- **Recovery overload**: returning node/region receives full traffic with cold caches; gradual ramp and request coalescing.

## Interview follow-ups

**Q: How fast must failover be?**
A: Set by error budget: 99.99% allows ~4.3 min/month, so minute-scale failover consumes the budget in one event.

**Q: What happens to in-flight requests?**
A: Ambiguous outcome; idempotency keys let clients retry safely and learn the true result.

**Q: How do you test failure handling?**
A: Chaos drills, game days, restore-from-backup rehearsals; untested runbooks are hypotheses.

**Q: Dependency slow, not down — worse?**
A: Often yes: threads pile up waiting. Timeouts, deadlines and bulkheads bound the damage.

**Q: Data corruption discovered after a week?**
A: Point-in-time restore plus event-log replay; immutable backups with retention beyond detection lag.

## Deeper mechanics

Two failure classes deserve explicit mention because candidates omit them. The first is slow failure: a dependency that responds in 10 seconds instead of failing fast, exhausting thread pools and connection pools while health checks still pass. Deadlines, timeouts and circuit breakers exist precisely for this grey failure, and bulkheads ensure one slow dependency cannot consume every thread. The second is bad-data failure: a poison message crashing consumers in a loop, a corrupted record breaking reads, or a buggy deploy writing invalid state that replication faithfully copies everywhere. Defences are schema validation at write boundaries, dead-letter queues with replay tooling, immutable backups predating detection lag, and canary deploys that limit how much bad state can be written before detection. Narrating one slow-failure and one bad-data scenario, alongside the standard node/AZ/region walk, covers the failure space interviewers actually probe and demonstrates operational experience beyond box redundancy.

## Deep dive — derivations, edge cases and decision rules

Failure narration gains force from availability arithmetic. Components in series multiply: if a request needs services with availabilities $A_1, \dots, A_n$ all up, composite availability is $\prod_i A_i$, so five dependencies at 99.9% each yield about 99.5% — roughly 3.6 hours of downtime a month — before your own code fails at all. Redundancy in parallel complements: two independent replicas at 99.9% give $1 - (1-A)^2 = 99.9999\%$ in the idealised model. The gap between the formula and reality is correlation. Shared availability zones, shared deploys, shared configuration pushes, and shared dependencies make failures coincide, so the honest derivation states the independence assumption and then attacks it: what single event kills both replicas?

$$A_{\text{series}} = \prod_{i=1}^{n} A_i, \qquad A_{\text{parallel}} = 1 - \prod_{i=1}^{n} (1 - A_i), \qquad \text{error budget} = (1 - A_{\text{SLO}}) \times \text{window}$$

Error budgets convert failover speed into a requirement. A 99.95% monthly SLO allows about 21.6 minutes of downtime; if detection takes 1 minute and promotion 2 minutes, one failover consumes roughly a seventh of the budget, so seven such events exhaust it. That arithmetic decides whether automatic failover is mandatory or manual runbooks suffice, and whether synchronous replication's latency cost is justified by an RPO near zero. RPO itself derives from replication mode: synchronous standby bounds loss at zero for acknowledged writes but couples write latency to the standby's round trip; asynchronous replication's loss window equals replication lag at the moment of failure, which grows under load precisely when failure is likeliest. Quorum systems split the difference: with $N$ replicas and write quorum $W$, a write survives $N - W$ replica losses, and choosing $W > N/2$ prevents two disjoint majorities from both accepting writes.

**Second worked example (hypothetical).** Take a hypothetical payments ledger running in three availability zones with a quorum store, $N = 3$, $W = 2$, $R = 2$. Losing one zone leaves a majority, so writes continue; capacity falls by a third, so peak utilisation across three zones must stay under about 66% for survivors to absorb load without queueing collapse — a sizing rule derived directly from the failure case, not from steady state. Suppose instead the design used a single primary with an asynchronous replica lagging 800 ms at peak and processing 5,000 writes/s: expected loss on primary death is about $5{,}000 \times 0.8 = 4{,}000$ acknowledged writes, each needing reconciliation against payment-provider records. Sensitivity: if lag spikes to 10 seconds during a traffic surge — plausible, since lag grows with write rate — loss becomes 50,000 writes. The narration should therefore quote RPO at peak lag, not average lag, and state the reconciliation mechanism that makes the loss recoverable rather than merely regrettable.

Edge cases are where cascades live. Retry amplification: if every client retries three times against a failing dependency, offered load quadruples at the worst moment, converting a partial outage into a total one; retry budgets, backoff with jitter, and circuit breakers bound the multiplier. Slow failure defeats health checks that only test liveness, so timeouts and latency-based ejection matter as much as crash detection. Split-brain during network partition is the correctness edge: fencing tokens or quorum intersection must ensure the old primary cannot keep accepting writes after promotion. Recovery itself is a failure mode — a returning region with cold caches receiving full traffic can fall over again, so gradual traffic ramping and cache warming are part of the failover story, not an afterthought. Bad data replicates faithfully, which is why backups must predate detection lag, not just the failure.

Decision rules: for each failure class state detection time, blast radius as a fraction of traffic, failover mechanism, RPO, and RTO, in that order. Size fleets so the surviving capacity after losing the largest failure domain still meets peak at safe utilisation. Prefer automatic failover when one manual incident would consume a large share of the error budget; prefer manual when split-brain risk outweighs downtime cost, and say which you chose. Bound every retry loop with a budget and every dependency call with a deadline. Treat untested failover as absent: game days and restore rehearsals are design components, not operational garnish.

### Sources

- Google, *Site Reliability Engineering*, chapter on addressing cascading failures: https://sre.google/sre-book/addressing-cascading-failures/
- Ongaro and Ousterhout, "In Search of an Understandable Consensus Algorithm" (Raft): https://raft.github.io/raft.pdf

## Cheat sheet

- Per failure: detection, blast radius, failover, RPO, RTO, user impact.
- Serial availability multiplies; parallel helps only if independent + automatic.
- Timeouts, backoff+jitter, circuit breakers, bulkheads stop cascades.
- Sync standby RPO≈0; async replica RPO = lag; backups RPO = interval.
- Untested failover/restore does not exist.

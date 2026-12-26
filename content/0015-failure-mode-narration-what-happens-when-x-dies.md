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

## Cheat sheet

- Per failure: detection, blast radius, failover, RPO, RTO, user impact.
- Serial availability multiplies; parallel helps only if independent + automatic.
- Timeouts, backoff+jitter, circuit breakers, bulkheads stop cascades.
- Sync standby RPO≈0; async replica RPO = lag; backups RPO = interval.
- Untested failover/restore does not exist.

---
title: Disaster recovery: RPO/RTO and pilot-light/warm-standby
group: 8 · Storage & files
order: 172
---
# Disaster recovery: RPO/RTO and pilot-light/warm-standby

## Definition
Disaster recovery (DR) is the plan and infrastructure to restore service after loss of a region, data centre, or provider account. RPO (recovery point objective) is the maximum acceptable data loss measured in time; RTO (recovery time objective) is the maximum acceptable downtime. Standard postures, cheapest to fastest: backup & restore, pilot light (core data replicated, minimal compute running), warm standby (scaled-down full stack running), and multi-site active/active.

## Intuition
DR is insurance with a deductible paid in engineering and idle capacity. The question is never "can we survive a region loss" in the abstract; it is "how many minutes of data and downtime can the business absorb, and what is that worth per month". Each posture buys a better RTO/RPO at a higher standing cost, and the right answer differs per system — payments and a marketing site should not share a posture.

## Diagram

```
Primary region ----async replication----> Standby region
[App + DB]                                [Pilot light / warm standby]
      |  region loss: detect -> promote -> shift DNS (RTO, RPO=lag)
      +----------------------------------> [Traffic]
```

## How it works / Formal theory
Data replication determines RPO: asynchronous replication gives RPO of seconds to minutes (replication lag at failure); synchronous gives near-zero RPO at latency cost and usually only within metro distance. Compute posture determines RTO: backup & restore (hours–days: provision, restore, replay), pilot light (tens of minutes: data layer live, app tier scaled from minimal), warm standby (minutes: full stack at reduced capacity, scale up and shift traffic), active/active (seconds: traffic shifts, both sites already serving). Failover mechanics: health checks and DNS/traffic steering (Route 53 health checks, global load balancers), runbooks or automation to promote replicas, fencing the old primary to prevent split-brain writes, and failback planning. The uncomfortable truths: untested DR fails (stale runbooks, missing secrets, quotas in the DR region, DNS TTLs), and dependencies (identity, third-party APIs, certificate issuance) often have their own regional assumptions.

```
standing cost:  backup/restore < pilot light < warm standby < active/active
RTO:            hours-days      tens of min   minutes       seconds
RPO:            backup interval replication lag (async)     ~0 only if synchronous
```

## Worked example
Hypothetical: a B2B SaaS with $2M/month revenue estimates region loss costs $50k/hour in credits and churn risk, and data loss beyond 5 minutes breaches contracts. Backup & restore (RTO ~8 hours) risks ~$400k per incident. Warm standby in a second region: database async replica (lag p99 20 seconds, RPO met), app tier at 25% capacity, standing cost $18k/month. Failover runbook: detect (5 min), promote replica, scale app tier, shift DNS with 60-second TTL — drilled RTO 25 minutes. Expected loss per incident ≈ $21k plus failover risk. Pilot light would cost $7k/month with RTO ~50 minutes. The team chooses warm standby and drills quarterly, including one drill that revealed the DR region lacked quota for the required instance count — exactly the class of failure drills exist to find.

Cloud mappings help in interviews: AWS describes backup/restore, pilot light, warm standby, and multi-site active/active; GCP and Azure use similar patterns with cross-region replicas, managed instance groups, and global load balancing. The provider changes the primitives, not the trade-off: standing cost buys recovery speed, replication mode bounds data loss, and only drills convert a diagram into a capability.

## Comparisons & trade-offs

| Posture | Standing cost | RTO | RPO | Complexity |
|---|---|---|---|---|
| Backup & restore | Lowest | Hours–days | Backup interval | Low |
| Pilot light | Low (data replicated) | Tens of minutes | Replication lag | Medium |
| Warm standby | Medium (scaled-down stack) | Minutes | Replication lag | Medium-high |
| Active/active | Highest (~2×) | Seconds | Conflict-dependent | Highest; data conflicts |

## Failure modes & traps
- DR plan never drilled; first real failover discovers missing quotas, secrets, certificates, or permissions.
- DNS TTLs of hours delaying traffic shift long after infrastructure is ready.
- Split-brain: old primary still accepting writes while the replica is promoted; fence before promoting.
- Replication lag spiking during the incident that causes failover, so RPO is worst exactly when needed.
- Dependencies with single-region assumptions (identity provider, payment gateway, licence server).
- Failback forgotten: running indefinitely in the DR region with no path home and degraded posture.
- Backups and DR in the same account, so account compromise defeats both.

## Interview follow-ups
**Q1: Choose a posture for a payments ledger vs an internal wiki.** Ledger: warm standby or active/active with tight RPO and drilled failover. Wiki: backup & restore; hours of downtime are acceptable.
**Q2: How do you achieve near-zero RPO across regions?** Synchronous replication is latency-bound (speed of light: ~1 ms per 100 km round trip minimum); beyond metro distance, accept async lag or use consensus with quorum across regions and pay write latency.
**Q3: What does a DR drill include?** Actual failover of traffic (or game-day simulation), replica promotion, dependency checks, timing against RTO, and failback. Tabletop-only drills miss quota/secret failures.
**Q4: Active/active data conflicts — how handled?** Partition data by home region, use conflict-free designs (CRDTs, last-writer-wins where acceptable), or single-writer per shard with regional failover.

## Cheat sheet
- RPO = acceptable data loss (time); RTO = acceptable downtime.
- Postures: backup/restore → pilot light → warm standby → active/active; cost rises as RTO falls.
- Async replication lag is your real RPO; sync replication is distance-limited.
- Fence the old primary before promoting a replica.
- Drill failover and failback; quotas/secrets/DNS TTL are classic surprises.
- Match posture to business cost of downtime per system.

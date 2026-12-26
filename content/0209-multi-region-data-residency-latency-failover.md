---
title: Multi-region: data residency, latency, failover
group: 10 · Reliability & SRE
order: 209
---
# Multi-region: data residency, latency, failover

## Definition

Multi-region design runs a system in geographically separate cloud regions to serve users near them, survive a regional disaster, and satisfy data-residency law. The three goals pull in different directions: latency wants data everywhere, residency wants data pinned to a jurisdiction, and failover wants a warm copy ready to take over. Cross-region physics dominates every decision — tens to over a hundred milliseconds of round-trip latency makes synchronous writes and consensus expensive, so replication is usually asynchronous and consistency becomes a designed compromise rather than a default.

## Intuition

Regions are far enough apart that light itself is the bottleneck: no engineering removes 70 ms between continents. That single fact explains most multi-region architecture — data is copied asynchronously, users are pinned to a home region, conflicts are resolved after the fact, and failover accepts losing the last seconds of writes. Designs that pretend regions are just bigger AZs discover physics during their first cross-region transaction.

## Diagram

```
[Users by region] --> [Region A] <--async replication--> [Region B]
   data residency pins some data; failover shifts traffic (DNS/anycast)
```

## How it works / Formal theory

Traffic steering uses GeoDNS or anycast to send users to the nearest healthy region, with health checks that withdraw a failed region. Data strategy is the hard core. Active-passive replicates asynchronously to a standby region; failover promotes it with RPO equal to replication lag. Active-active accepts writes in multiple regions and needs conflict handling: partition users or entities to a home region (single writer per entity, others read replicas), last-writer-wins with its data-loss semantics, or CRDTs for data types that merge cleanly.

```
RTT: intra-region AZ ~1 ms; cross-region 30–150 ms (speed of light + routing)
sync write cost ≥ 1 cross-region RTT per commit — usually prohibitive
RPO (async) = replication lag, seconds to minutes under load
residency: data class → allowed regions; routing must enforce, not assume
```

Data residency adds a routing constraint with legal force: EU personal data under GDPR transfer rules, Indian data under DPDP and sectoral localisation (payments data in India per RBI directions), health and government data with stricter pinning. The system needs a data-classification map, per-region storage, and proof that backups, logs, analytics exports, and support access do not leak data across borders — the copies people forget are the ones regulators find.

Failover mechanics mirror AZ failover at larger scale and slower speed: detection, promotion, traffic shift via DNS with TTL-bounded delay, and the return journey — failback — which is its own risky migration once the primary region recovers with divergent data. Capacity in the standby region must absorb full load or a defined degraded subset, and quotas, certificates, and third-party dependencies must exist there before the event, not be provisioned during it.

## Worked example

Hypothetical: a SaaS product serves EU and Indian users from Frankfurt and Mumbai regions, each user's data pinned to their home region for residency, with the other region holding only encrypted backups that satisfy transfer rules. A Frankfurt outage fails EU traffic to a warm standby in Ireland — same residency boundary — with 8 seconds of replication lag as RPO and 4 minutes of DNS-shifted RTO. The tempting alternative, failing EU users over to Mumbai's spare capacity, is legally unavailable regardless of technical elegance. Meanwhile cross-region synchronous writes were rejected early: adding a 90 ms RTT to every commit would have tripled write latency for all users to insure against a rare regional loss.

## Comparisons & trade-offs

| Option | Strengths | Costs / when it loses |
|---|---|---|
| Active-passive cross-region | Single writer, simpler consistency, residency-friendly | RTO minutes, RPO = replication lag, standby cost |
| Active-active, home-region pinning | Local latency, single writer per entity, clean residency | Cross-region reads stale; user migration between regions is work |
| Active-active, multi-writer + CRDT/LWW | Writes survive region loss with no promotion | Conflict semantics leak into product; LWW silently loses updates |
| Single region, multi-AZ only | Cheapest, simplest, strong consistency | Regional disaster or residency demand is unanswerable |

## Failure modes & traps

- Treating regions like AZs and attempting synchronous cross-region transactions, destroying write latency for everyone.
- Residency enforced in the primary database while backups, logs, analytics, or support tooling copy data across borders.
- Standby region lacking quotas, certificates, secrets, or third-party allowlisting, so failover stalls on provisioning.
- DNS TTLs of an hour delaying traffic shift long after the standby region is ready.
- No failback plan, leaving the system running in the failover region with divergent data and no safe route home.
- Active-active last-writer-wins on data where lost updates are unacceptable, such as balances or inventory.

## Interview follow-ups

**Q1. Why is cross-region sync replication rare?** Each commit pays at least one 30–150 ms RTT, coupling write latency and availability to the inter-region link for insurance against rare events.

**Q2. How does residency change failover?** The failover target must be inside the legal boundary; spare capacity in the wrong jurisdiction is unusable however ready it is.

**Q3. Home-region pinning vs multi-writer?** Pinning keeps single-writer consistency and residency clean at the cost of stale remote reads; multi-writer buys write availability with conflict complexity.

**Q4. What is RPO in async failover?** Replication lag at the moment of failure — seconds to minutes of writes that must be reconciled or accepted as lost.

## Cheat sheet

- Cross-region RTT 30–150 ms ⇒ async replication, designed consistency compromises.
- GeoDNS/anycast steering with health-based withdrawal; mind DNS TTLs.
- Residency pins data and failover targets; audit backups/logs/analytics copies.
- Home-region pinning: single writer per entity, stale remote reads.
- Plan failback as carefully as failover; standby needs quotas/certs pre-provisioned.

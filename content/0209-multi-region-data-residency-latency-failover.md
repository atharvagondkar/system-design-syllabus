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

## Deep dive — derivations, edge cases and decision rules

Distance sets a hard floor under multi-region design. Light in fibre travels roughly 200 km per millisecond round-trip terms aside, so regions 8,000 km apart have a round-trip time near 80 ms before routing and processing; no engineering removes this. A synchronous cross-region commit therefore costs at least one such RTT, and a transaction doing $k$ sequential cross-region round trips costs $k$ RTTs, which is why chatty protocols that are fine across AZs collapse across regions. Asynchronous replication trades that latency for a recovery point objective equal to replication lag, and lag itself obeys a queueing relation: if writes arrive at rate $\lambda_w$ and the replication link drains at $\mu_r$, lag grows whenever $\lambda_w>\mu_r$ during bursts, so RPO must be specified at peak write rate, not average. Failover time decomposes additively — detection plus decision plus promotion plus traffic shift — and DNS-based shifting adds the resolver TTL distribution, meaning RTO is a percentile over clients, not a single number. Availability gain also saturates: two regions each at 99.9% give 99.9999% only if failures are independent and failover is perfect; with failover success probability $p$, effective availability is closer to $a + (1-a)p\,a$, so a 90%-reliable failover caps the gain well below the naive product.

$$RTT_{min} \approx \frac{2d}{v_{fibre}}, \qquad A_{eff} \approx a + (1-a)\,p\,a$$

Residency adds a constraint satisfaction layer on top: the set of legal failover targets is the intersection of regions that are technically ready and jurisdictionally permitted, and that intersection can be empty for a given data class.

**Second example (hypothetical).** A health-records platform runs primary in one EU region with asynchronous standby in a second EU region 1,200 km away, RTT about 14 ms, replication lag 3 s at peak, and DNS TTL 60 s. Expected RPO is roughly 3 s of writes; RTO is detection 60 s plus promotion 90 s plus TTL tail, so most clients shift within about 4 minutes. Sensitivity: if write volume doubles during a vaccination campaign and replication bandwidth is fixed, lag can grow from 3 s to minutes, silently degrading RPO while dashboards still show replication as healthy — alert on lag seconds, not link status. If TTL were halved to 30 s, RTO improves modestly but DNS query volume doubles and some resolvers ignore TTL anyway, so the tail is set by client behaviour you do not control.

Edge cases beyond residency leakage into logs and backups: split-brain during a network partition where both regions accept writes and reconciliation has no correct answer for balances; failover triggered by a monitoring fault rather than a real regional loss, causing an unnecessary promotion with data loss; certificates, secrets and third-party allowlists that exist in the primary but not the standby; and data-residency rules that permit storage abroad but not processing, which invalidates a standby that runs analytics. Failback is its own edge case: after hours in the standby, reverse replication volume may exceed the window in which the primary can catch up without throttling production.

Decision rules: if write latency budget is below one cross-region RTT, then use asynchronous replication or home-region pinning because synchronous commit is physically excluded. If RPO must be near zero for a data class, then keep that class single-region multi-AZ or pay for synchronous replication to a nearby region, because async lag at peak will violate it. If failover has not been rehearsed end to end, then assume $p$ is low and invest in rehearsal before a second standby, because untested failover dominates the availability equation. If residency restricts processing, then choose standby regions inside the jurisdiction even at higher latency, because legal unavailability is still unavailability. If users are globally distributed but data is partitionable by tenant, then prefer home-region active-active over global active-active, because single-writer-per-tenant removes conflict resolution from the critical path.

### Sources
- [AWS Prescriptive Guidance — Multi-Region Architecture](https://docs.aws.amazon.com/prescriptive-guidance/latest/security-reference-architecture/multi-region-architecture.html)
- [Amazon Route 53 — DNS Failover](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/dns-failover.html)

## Cheat sheet

- Cross-region RTT 30–150 ms ⇒ async replication, designed consistency compromises.
- GeoDNS/anycast steering with health-based withdrawal; mind DNS TTLs.
- Residency pins data and failover targets; audit backups/logs/analytics copies.
- Home-region pinning: single writer per entity, stale remote reads.
- Plan failback as carefully as failover; standby needs quotas/certs pre-provisioned.

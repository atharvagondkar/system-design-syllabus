---
title: Multi-region active-active design
group: 13 · Architecture patterns
order: 262
---
# Multi-region active-active design

## Definition
Multi-region active-active design runs the same service in two or more regions simultaneously, all serving production traffic, with data replicated between them and traffic routed by latency, geography, or load. It buys low latency for global users, survival of a full region loss without failover delay, and capacity headroom — at the price of the hardest data problems in distributed systems: write conflicts, replication lag, consistency trade-offs, and split-brain risk. It is justified when latency, availability, or residency requirements genuinely demand it, not as a default badge of sophistication.

## Intuition
Active-passive waits for disaster, then promotes. Active-active has no promotion moment — every region is already live — but every write must reconcile with concurrent writes elsewhere, across links with 50–150 ms latency that physics will not negotiate. The design centre is therefore data: which data can be eventually consistent, which needs a home region, and what conflict resolution the business can tolerate.

## Diagram

```
[Region A: writes] <--async replication + conflict rules--> [Region B]
   route users to nearest; each region <=50% peak to absorb the other
```

## How it works / Formal theory
**Traffic routing.** GeoDNS/anycast/global load balancer sends users to the nearest healthy region; health-based withdrawal removes a failing region in DNS-TTL or anycast-convergence time. Session/data affinity may pin users to a home region for consistency while still serving reads globally.

**Data replication patterns.** (1) Single-writer per entity with home region: writes route to the entity's home, reads served locally from replicas — avoids conflicts, adds write latency for far users, home-region loss blocks writes for its entities. (2) Multi-writer with conflict resolution: last-writer-wins (simple, silently loses updates — acceptable for profile fields, dangerous for money), CRDTs (counters, sets, LWW registers with vector clocks), or application-level merge. (3) Globally consistent databases (Spanner-style TrueTime/consensus across regions): strong consistency with write latency bounded by inter-region RTT to quorum — pay latency on every write for correctness. (4) Partition by tenant/geography: each tenant's data lives primarily in one region (data residency bonus), cross-region access is the exception.

**Consistency budget.** Replication lag is typically sub-second to seconds; read-your-writes across regions is not free — route a user's reads to their write region briefly, or use session consistency tokens. CAP in practice: during inter-region partition, active-active chooses availability with divergence (then reconciliation) or consistency with regional write refusal — decide per data type in advance.

**Operational costs.** Schema/config/flag changes roll across regions with compatibility windows; capacity must absorb a region loss (N regions each running at ≤(N−1)/N utilisation for critical tiers — two regions means ≤50% each if either must absorb all traffic); testing includes region-kill game days, because untested active-active is a hypothesis. Cross-region data transfer costs and replication bandwidth are line items, not rounding errors.

## Worked example
Hypothetical: a collaboration product serves users in North America, Europe, and Asia; single-region p95 latency for Asian users is 280 ms against a 150 ms target, and a region outage last year cost 4 hours. Design: three active regions, documents homed to creator's region (single-writer per document, operational-transform/CRDT for concurrent editing within the home region), reads served from local replicas with lag typically under 1 s, user/profile data multi-writer LWW with vector-clock tie-breaking, billing single-writer in one region with async replication (correctness over latency). Capacity: each region provisioned for 60% of global peak so losing one region leaves two at 90% — tight but survivable with load shedding of non-critical features. Game day: region evacuated quarterly by shifting routing weights, verifying lag, error budgets, and runbooks. Modelled benefit: p95 latency under 120 ms in all regions, region loss becomes a capacity event instead of an outage.

## Comparisons & trade-offs
| Data pattern | Write latency | Conflicts | Consistency | Fits |
|---|---|---|---|---|
| Home-region single-writer | RTT to home for far users | None | Strong at home, lagging reads elsewhere | Documents, tenants, accounts |
| Multi-writer LWW | Local | Silent loss | Eventual | Profile, preferences, presence |
| CRDTs | Local | Merged by design | Eventual, convergent | Counters, sets, collaborative state |
| Global consensus (Spanner-style) | Inter-region quorum RTT | None | Strong/external | Money, inventory invariants |
| Partition by tenant/geo | Local for most | Rare cross-partition | Strong within partition | Residency, B2B tenancy |

## Failure modes & traps
- **Multi-writer everything with LWW**, silently losing financial updates to clock skew.
- **Capacity at 90% per region**, so region loss cascades into overload of survivors.
- **Untested region evacuation** — routing, lag, and quota surprises during the real event.
- **Read-your-writes violations** confusing users whose writes vanish on cross-region reads.
- **Split-brain without fencing** during partitions: both sides accepting writes that cannot merge.
- **Ignoring transfer costs** of replication and cross-region chatter in unit economics.
- **Active-active for a regional user base**, paying global complexity for no latency/availability need.

## Interview follow-ups
**Q: When is active-active worth it?** A: Global latency targets, region-loss survival without failover, or residency forcing regional processing — with data that tolerates eventual consistency or home-region writes. Otherwise active-passive is cheaper and safer.

**Q: How do you avoid write conflicts?** A: Prefer single-writer per entity/tenant (home region) or partition data geographically. Reserve multi-writer for data with safe merge semantics (CRDTs, LWW on non-critical fields).

**Q: Capacity planning for region loss?** A: Survivors must absorb peak: with N regions, run each at ≤(N−1)/N of capacity for critical tiers, plus load-shedding plans. Two regions at 80% each cannot survive losing one.

**Q: Read-your-writes across regions?** A: Pin session reads to the write region for a window, use consistency tokens/version checks, or accept and design UX for lag. Free global read-your-writes does not exist.

**Q: Partition between regions — what happens?** A: Pre-decided per data type: continue available with divergence and reconciliation, or refuse writes to preserve consistency. The worst outcome is deciding during the incident.

## Deep dive — derivations, edge cases and decision rules

**Capacity, lag, and conflict probability.** Active-active capacity must survive losing a region: with $N$ regions sharing peak load $L$ evenly, each region must be provisioned for at least $L/(N-1)$ so survivors absorb the loss, meaning total provisioned capacity is $NL/(N-1)$ and the overhead factor is $N/(N-1)$ — double for two regions, 1.5 times for three, 1.33 for four. Replication lag follows queueing on the inter-region link: if write rate $\lambda$ approaches replication bandwidth $\mu$ in operations per second, lag grows as utilisation $\rho=\lambda/\mu$ approaches 1, and a burst of writes creates a backlog that drains at $\mu-\lambda$. Conflict probability for multi-writer data can be estimated: if an entity receives writes at rate $r$ across regions and replication delay is $d$, the chance a second write lands within the vulnerable window is roughly $1-e^{-rd}\approx rd$ for small $rd$. Entities with high $r$ therefore need home-region ownership or consensus, while rarely written entities tolerate last-writer-wins.

$$\text{capacity per region}\ge\frac{L}{N-1} \qquad P(\text{conflict})\approx r d$$

Read-your-writes adds a session constraint: a user whose write replicated with lag $d$ must be routed to the write region, or given a version token, for at least $d$ seconds, coupling routing to data state.

**Second example (hypothetical).** A fitness app runs active-active in 3 regions with global peak 90,000 requests per second, 30,000 per region normally. Each region is provisioned for 45,000 so two survivors can carry 90,000, an overhead factor of 1.5. Profile updates arrive per user at most once per hour, so $r\approx0.00028$ per second and with $d=0.8$ seconds conflict probability per update is about 0.02%, acceptable for last-writer-wins. Sensitivity check: if regions drop from three to two, per-region provisioning must rise to the full 90,000, doubling total capacity cost; if replication delay doubles to 1.6 seconds during link congestion, conflict probability and read-your-writes pinning windows both double. If a viral challenge makes one leaderboard entity receive 50 writes per second, $rd\approx40$, so conflicts are certain and that entity needs a single-writer design or a counter CRDT, not LWW.

**Edge cases beyond the usual list.** Global load balancer health checks can flap a region in and out, causing traffic oscillation worse than a clean withdrawal. Schema changes must roll region by region with compatibility windows, or replication breaks mid-deploy. Unique ID generation without coordination can collide across regions if it embeds timestamps and local counters. Rate limits enforced per region let users multiply their allowance by switching regions. A region that is partitioned but still serving writes creates divergence that reconciliation tooling must merge, including deletes that need tombstones retained longer than the partition. Certificate expiry or DNS misconfiguration in one region can mimic region failure and trigger unnecessary traffic shifts. Backups taken per region at different times cannot be combined into a globally consistent restore point without coordination.

**Decision rules.** If $N=2$ and capacity cost matters, then question active-active because survivor provisioning doubles capacity. If entity write rate times replication delay is not far below one, then assign a home region or use consensus because conflicts will be routine, not rare. If users must read their own writes immediately, then pin sessions or use consistency tokens because lag makes global reads stale. If data is partitionable by tenant or geography, then partition it because avoiding cross-region writes beats resolving their conflicts. If region evacuation has never been drilled, then treat availability claims as unproven because routing, quotas, and lag surprises appear only under real shifts. If latency targets are already met from one region, then stay active-passive because active-active complexity buys nothing.

### Sources
- [Amazon DynamoDB Global Tables](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/GlobalTables.html)
- [Google Cloud Spanner: TrueTime and external consistency](https://cloud.google.com/spanner/docs/true-time-external-consistency)

## Cheat sheet
- All regions live; routing by geo/health; the hard problem is data, not traffic.
- Single-writer home region per entity/tenant avoids conflicts; CRDT/LWW only where merge is safe.
- Global consensus buys strong consistency at inter-region RTT per write.
- Capacity: each region ≤(N−1)/N utilisation or region loss cascades.
- Quarterly region-evacuation game days; pre-decide partition behaviour per data type.

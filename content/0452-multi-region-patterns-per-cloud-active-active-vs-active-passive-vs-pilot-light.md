---
title: Multi-region patterns per cloud: active-active vs active-passive vs pilot light
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 452
---
# Multi-region patterns per cloud: active-active vs active-passive vs pilot light

> 18.5 Reliability, DR, compliance & FinOps · Priority P0

## Definition

Multi-region patterns place workloads across cloud regions for latency, resilience or residency: active-active (all regions serve traffic), active-passive (standby promoted on failure), pilot light (minimal core running, scale up on disaster), and backup-restore (data copied, infrastructure rebuilt). Each step up buys lower RTO/RPO with money and complexity.

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           |   active-active vs active-passive vs   |
           |              pilot light               |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

Regions fail rarely and completely — power, networking, control-plane incidents. The pattern choice is an insurance decision: premium paid continuously (duplicate capacity, data replication, operational complexity) against outage cost multiplied by probability. Most workloads need less than they first claim.

## How it works

Pattern ladder:
- **Backup & restore**: cross-region backups/snapshots, IaC to rebuild; RTO hours, RPO backup interval; cheapest, suits internal systems.
- **Pilot light**: core data replicated continuously, minimal compute running (or off), scale up on declaration; RTO tens of minutes, RPO near-zero for replicated data.
- **Warm standby / active-passive**: scaled-down full stack in secondary region, traffic shifted by DNS/anycast health checks; RTO minutes.
- **Active-active**: all regions serve, data replicated multi-writer or partitioned by geography; RTO near-zero, but conflict resolution, consistency and testing complexity peak.

Data layer decides feasibility: async replication (Aurora Global, Cloud SQL cross-region replicas, Azure SQL geo-replication) gives RPO seconds with single-writer simplicity; multi-writer (DynamoDB global tables, Cosmos multi-region writes, Spanner) enables true active-active with conflict semantics to design around. Object storage cross-region replication, queue replication and cache warming complete the picture. Stateless tiers are easy — same image, anycast/DNS steering (Front Door, global LB, Route 53/Global Accelerator), config and secrets replicated.

Failure mechanics: health-based traffic shifting must distinguish region failure from application bug (shifting traffic to a region running the same bad deploy helps nobody); split-brain prevention for writers (fencing, promotion procedures); dependency mapping — identity, DNS, certificate issuance and control planes may themselves be regional or global with different failure modes.

```
annual_cost(pattern) ≈ duplicate_capacity + replication_traffic + operational_complexity
expected_loss ≈ outage_probability × outage_hours × revenue_per_hour   (compare honestly, include reputation/regulatory terms)
```

Testing is the pattern: game days shifting real traffic, AZ/region evacuation drills, restore-from-backup timing. Untested multi-region is a diagram, and failover under load routinely discovers quota, capacity and DNS TTL surprises.

Operational readiness decides whether the pattern works on the day: runbooks for declaration, promotion and failback; pre-provisioned quota and capacity reservations in the secondary region; secrets, certificates and DNS validated in both regions continuously, not copied during the incident. Chaos practice progresses from AZ evacuation to full region traffic shift during business hours once confidence is earned. Cost reviews revisit the pattern yearly — a workload that justified warm standby at launch may, after architecture changes, qualify for pilot light, and the reverse happens when a side product becomes revenue-critical.

## Worked example

Hypothetical SaaS: $200k/hour revenue at peak, customers in EU/US, RTO target 15 minutes, RPO 1 minute. Active-active judged overkill: data is single-writer relational. Design: active-passive warm standby — Aurora Global with secondary region read replica promoted on failure (RPO ~1 s), EKS clusters in both regions (secondary at 25% capacity, autoscale on promotion), Front Door health-probed steering, secrets/config replicated, quarterly failover game day shifting 100% traffic for 2 hours. Cost ≈ 35% premium over single-region. If a future requirement demands zero-downtime regional loss or data-residency partitioning by continent, the design evolves to cell-based active-active with per-region data ownership — a product architecture change, not a toggle.

## Comparisons & trade-offs

| Pattern | RTO | RPO | Cost premium | Complexity |
|---|---|---|---|---|
| Backup & restore | Hours | Backup interval | ~5–10% | Low |
| Pilot light | 10s of minutes | Seconds–minutes | ~10–25% | Medium |
| Warm standby | Minutes | Seconds | ~30–60% | Medium-high |
| Active-active | ~Zero | ~Zero (with conflicts) | 80–100%+ | High |

## Failure modes & traps

Failover never tested under real load; secondary region lacking quota/capacity when everyone fails over simultaneously; DNS TTLs delaying shift beyond RTO; data replication lag spiking exactly during the incident; split-brain dual writers corrupting data; global dependencies (identity, DNS) failing with the region; bad deploy replicated everywhere before detection — stagger regional rollouts.

## Interview follow-ups

**Q: Active-active data conflicts?** A: Partition writes by geography/tenant where possible; else last-writer-wins with conflict detection, or CRDTs/Spanner-style consistency at a price.

**Q: How do you decide RTO/RPO?** A: Business impact per hour by workload tier, regulatory requirements, cost curve per pattern — signed off by product, not engineering alone.

**Q: Cell-based architecture?** A: Partition users into independent cells (region/AZ-scoped stacks) limiting blast radius; routing layer maps tenants to cells; scales the pattern beyond two regions.

**Q: Failover automation level?** A: Automated for stateless traffic shift; human-declared for writer promotion where split-brain risk exists, with runbooks and drills.

**Q: Multi-region vs multi-cloud for resilience?** A: Multi-region covers most failures; multi-cloud adds provider-exit insurance at large complexity cost — justify separately.

## Cheat sheet

- Ladder: backup-restore → pilot light → warm standby → active-active.
- Data replication model decides the achievable pattern.
- Anycast steering fails over faster than DNS; mind TTLs either way.
- Stagger deploys by region; test failover with real traffic quarterly.
- Price the insurance premium against expected outage loss explicitly.

## Primary sources


- AWS Documentation, Well-Architected Framework pillars (six pillars): https://docs.aws.amazon.com/wellarchitected/latest/framework/workloads.html
- AWS Documentation, What Is AWS Control Tower? (landing zone, controls, Account Factory): https://docs.aws.amazon.com/controltower/latest/userguide/what-is-control-tower.html
- Google Cloud Documentation, Landing zone design in Google Cloud: https://cloud.google.com/architecture/landing-zones

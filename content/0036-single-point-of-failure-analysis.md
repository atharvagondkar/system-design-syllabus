---
title: Single point of failure analysis
group: 2 · Fundamentals
order: 36
---
# Single point of failure analysis

> 2.2 Performance concepts · Priority P0

## Definition

A single point of failure (SPOF) is any component whose failure alone takes down the system or a critical function: one load balancer, one primary database without standby, one AZ, one DNS provider, one third-party API, one person with the only credentials. SPOF analysis systematically hunts these layer by layer and replaces each with redundancy plus tested failover — or consciously accepts the risk with quantified impact.

## Intuition

Availability is capped by the weakest serial link: a system of five-nines components behind a single load balancer is a single-load-balancer-availability system. Redundancy theatre — replicas that cannot be promoted, backups never restored, multi-AZ apps fronting a single-AZ database — is common because drawing a second box is easier than engineering failover. The analysis discipline is to ask, for every box and arrow: "if this dies at peak, what exactly happens, minute by minute?"

## Diagram

```text
Client --> DNS(1) --> LB(1) --> App fleet --> DB primary(1) --> Disk
              ^          ^                        ^
              SPOF       SPOF                     SPOF
Availability = product of serial parts; weakest link caps the system.
Fix each: redundant DNS, LB pair/anycast, replica + automated failover.
```

## How it works / Formal theory

Layer-by-layer hunt:

```text
edge:      DNS provider, CDN, TLS certificate expiry, domain registrar
network:   LB (single instance/AZ), NAT gateway, VPN link, BGP config
compute:   single instance, single AZ fleet, one region
data:      primary DB, single cache node, queue broker, object storage config
deps:      payment/auth/maps provider, email sender, time source
process:   deploy pipeline, config push, one admin, undocumented runbook
```

For each candidate: failure probability/rate, blast radius, detection time, failover mechanism (automatic/manual), RPO/RTO, and correlation with other redundancies (shared AZ, shared deploy, shared config are hidden SPOFs).

Availability composition:

```text
serial:   A = A1 x A2 x ... x An      (SPOF dominates the product)
parallel: A = 1 - (1-A1)(1-A2)        (only if independent + auto-failover)
99.9% app x 99.9% DB x 99.0% single LB = ~98.8% system
```

Redundancy patterns by layer: anycast/multi-provider DNS; LB across AZs (managed LBs are themselves redundant — say so rather than drawing one box); stateless fleets across ≥2 AZs with capacity headroom to lose one; DB synchronous standby with automated promotion and fencing; queue replication across AZs; multi-region for region-loss tolerance where error budget demands it; dependency fallbacks (queue-and-retry, degraded mode, secondary provider).

Capacity check after failure: surviving capacity must carry peak load, or redundancy converts outage into overload collapse. N+1 or AZ-loss headroom (run 3 AZs at ≤66% peak utilisation) is part of the design, not an afterthought.

## Worked example (hypothetical)

Hypothetical order system review. Initial sketch: single-region, app fleet 3 AZs, primary DB with async replica (manual promotion), Redis single node for sessions, one payment provider, DNS single provider.

Findings and fixes: DB promotion manual → RTO ~1 hour, exceeds 99.95% budget (21.6 min/month) in one event; fix automated failover with synchronous standby in another AZ, RTO <1 min, RPO≈0. Redis single node → session loss logs everyone out; fix replicated cache with automatic failover, or stateless tokens. Payment provider → checkout hard-down on provider outage; fix queue orders as pending-payment plus secondary provider routing. DNS provider → multi-provider secondary. AZ capacity: fleet at 85% peak across 3 AZs → losing one AZ overloads survivors; fix autoscaling headroom to ≤66%.

```text
before: DNS(1) -> LB -> app(3 AZ) -> DB primary (manual failover)
                                  -> Redis(1) -> payment(1)
after:  DNS(2 providers) -> LB(multi-AZ) -> app(3 AZ, 66% util)
        -> DB sync standby auto-failover; cache replicated;
           payments queued + dual provider
```

## Comparisons & trade-offs

| Redundancy | Protects against | Cost / new risk |
|---|---|---|
| Multi-AZ fleet | AZ loss | Capacity headroom, cross-AZ latency/fees |
| Sync DB standby | Node/AZ loss, RPO≈0 | Write latency, failover complexity |
| Multi-region | Region loss | Consistency, cost ~2x, data residency |
| Dual providers | Dependency outage | Integration + reconciliation effort |
| Manual failover | Rare failures | RTO hours; human error under pressure |

## Failure modes & traps

- **Redundancy without failover**: replicas exist, promotion untested or manual.
- **Correlated copies**: replicas in same AZ/rack, same bad deploy everywhere.
- **Capacity shortfall post-failure**: survivors overload and cascade.
- **Config/control-plane SPOF**: one bad config push or expired cert downs redundant fleet.
- **Accepting SPOF silently**: sometimes correct for cost, but must be explicit with impact.

## Interview follow-ups

**Q: Find SPOFs in your design — walk layers.**
A: DNS, LB, AZs, DB primary, cache, queue, third parties, deploy/config path; state failover per layer.

**Q: Managed LB — still a SPOF?**
A: Managed LBs are multi-AZ redundant internally; residual risk is provider control plane, accepted or mitigated multi-region.

**Q: When accept a SPOF?**
A: When failure cost × probability is below redundancy cost — internal tools, batch systems with slack.

**Q: How to verify redundancy works?**
A: Failure drills/game days, automated failover tests, restore rehearsals; measure RTO/RPO.

**Q: Split-brain during DB failover?**
A: Fencing/quorum so old primary cannot accept writes after promotion.

## Deeper mechanics

Human and process single points of failure complete the analysis. One engineer who alone understands the billing system, credentials held by one person, a runbook that exists only in a chat thread, a deploy pipeline only one team can unblock — each can extend an outage as surely as a single database. Mitigations are organisational redundancy: shared on-call rotations, documented and rehearsed runbooks, break-glass access procedures, and blameless postmortems that distribute knowledge. Change itself is a leading outage cause, so progressive delivery — canaries, feature flags, automatic rollback on error-budget burn — reduces the blast radius of the most frequent failure trigger. Dependency on a single cloud region or provider is the largest-scale version of the same question, answered by error budget and regulatory needs rather than fashion. Including one process SPOF and one change-management control in an interview answer rounds out the purely technical redundancy story and reflects how availability is actually achieved in operating organisations.

## Cheat sheet

- Hunt layer by layer: DNS, LB, AZ, DB, cache, queue, deps, process.
- Serial availability multiplies; weakest link caps the system.
- Redundancy = copies + automatic tested failover + surviving capacity.
- Watch correlation: shared AZ/deploy/config defeats copies.
- Accept SPOFs only explicitly, with quantified impact.

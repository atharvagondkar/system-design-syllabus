---
title: Migration patterns: rehost, replatform, refactor, retire — and strangler fig
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 461
---

## Definition

Cloud migration patterns describe how much of an application changes as it moves. The classic set, from AWS's 7 Rs, includes retire (switch off), retain (keep on premises), rehost (lift-and-shift to cloud VMs), relocate (move hypervisor-level, such as VMware to cloud), replatform (lift, tinker, and shift, for example to a managed database), repurchase (replace with SaaS), and refactor (re-architect for cloud-native services). The strangler fig pattern is an incremental replacement strategy: route traffic through a facade, implement new slices behind it one at a time, and shrink the legacy system until it can be retired.

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           | rehost, replatform, refactor, retire - |
           |           and strangler fig            |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

Migration is a portfolio decision, not a per-application beauty contest. Most estates contain applications nobody should refactor: stable, low-change systems whose value is that they work. Rehosting them buys data-centre exit and hardware refresh avoidance quickly. Refactoring pays only where change velocity, scale elasticity, or unit cost will repay months of engineering. The strangler fig exists because big-bang rewrites of revenue systems have a notorious failure record; slicing by business capability keeps the system earning while it changes underneath.

## How it works / Formal theory

Assess each application on business criticality, change frequency, technical health, licence constraints, data gravity, and coupling. Score the options with total cost over a horizon, including the cost of running both sides during transition:

```text
option_cost = migration_effort + dual_run_months x dual_run_cost
            + run_cost_per_year x horizon + risk_premium
refactor if (annual_saving + velocity_value) x horizon > refactor_cost - rehost_cost
```

Rehosting needs landing-zone foundations first: network, identity, backup, and observability, plus right-sizing because on-premises VMs are typically over-provisioned. Replatforming swaps self-managed components for managed equivalents, database to RDS/Cloud SQL/Azure SQL, queue to a managed broker, cutting patching toil without changing application logic. Refactoring decomposes along domain boundaries, introduces event-driven integration, and adopts serverless or container platforms.

Strangler fig mechanics: put a routing layer (API gateway, reverse proxy, or DNS-weighted facade) in front of the legacy system; for each capability, build the new implementation, synchronise data (change data capture from legacy tables is common), shift a slice of traffic, compare outputs, then cut over fully and delete the legacy slice. The facade also absorbs protocol translation so clients never change twice.

## Worked example

Hypothetical: a retailer has 120 applications and a data-centre lease ending in 18 months. Discovery finds 15 can retire, 70 rehost as-is, 25 replatform onto managed databases, and 10 justify refactor, including the order platform. The order platform migrates by strangler fig: a gateway fronts the legacy monolith; product catalogue reads move first (low risk, cacheable), then basket, then checkout last because it touches payments. Change data capture keeps the new order store fed from legacy tables during transition, and shadow traffic compares totals before each cutover. Dual-run cost is budgeted for nine months. The lease deadline is met by the rehost wave, while refactor value arrives on its own schedule instead of blocking the exit.

## Comparisons & trade-offs

| Pattern | Speed | Change risk | Cloud benefit captured | Fits |
|---|---|---|---|---|
| Retire | Fastest | None after switch-off | Full saving | Unused or duplicated apps |
| Rehost | Weeks per wave | Low | Data-centre exit, elasticity limited | Stable, low-change systems |
| Replatform | Weeks-months | Medium-low | Managed services cut toil | Self-managed DB/queue burden |
| Repurchase | Medium | Process change risk | SaaS feature velocity | Commodity functions like CRM |
| Refactor | Months+ | Highest | Elasticity, velocity, unit cost | Differentiating, fast-changing systems |
| Strangler fig | Incremental | Spread over slices | Progressive, revenue-safe | Large monoliths that cannot stop |

The common failure is choosing refactor for everything, which converts a migration programme into a multi-year rewrite with a lease deadline attached.

## Failure modes & traps

- Lift-and-shift of over-provisioned VMs at cloud list prices, producing a bill higher than the data centre and a backlash against the programme.
- Licence traps: software licensed per core or per socket can explode in cost or breach terms on cloud instance shapes.
- Data gravity ignored: the application moves but its database stays, and every query pays WAN latency.
- Dual-run without an end date: both systems live for years, doubling cost and halving clarity about which is authoritative.
- Strangler facade becomes permanent, accumulating translation logic nobody owns.
- Migration waves ordered by technical ease while the hardest, most coupled systems are left until the deadline is immovable.

## Interview follow-ups

**Q: Rehost versus refactor, how do you decide?** A: By change frequency, differentiation, and maths over a horizon: refactor only where velocity or unit-cost savings repay the effort; rehost stable systems to exit facilities fast.

**Q: What is the strangler fig pattern?** A: A facade routes traffic; new implementations replace legacy slices capability by capability with data sync and shadow comparison until the legacy system is empty.

**Q: Why do migrations cost more than expected?** A: Dual-running, licence terms, data transfer and egress, right-sizing skipped, and the landing zone and operating model arriving after the first wave.

**Q: How do you sequence waves?** A: Foundations first, then low-risk applications to prove the platform, then coupled systems with their dependencies mapped; hardest last only if the deadline allows.

**Q: When is retain the right answer?** A: Latency to local equipment, residency or air-gap rules, or a system near end-of-life where migration spend cannot be recovered.

## Deep dive — derivations, edge cases and decision rules

### Payback horizon decides the R, application by application

For one application, compare rehost and refactor over horizon $H$ years. Refactor costs extra effort $\Delta E$ up front, saves $\Delta r$ per year in run cost, and adds velocity value $v$ per year (faster change, fewer incidents). It pays when

$$H \, (\Delta r + v) > \Delta E \qquad\Longleftrightarrow\qquad H^{*} = \frac{\Delta E}{\Delta r + v}$$

with $H^{*}$ the break-even horizon. Discounting and dual-run costs push $H^{*}$ out; a hard data-centre exit date caps $H$ effectively, because refactor value arriving after the lease ends does not help meet it. Strangler-fig slicing has its own rate equation: if the monolith has $K$ capabilities and each slice takes $t$ weeks including data sync and shadow validation, total migration is $K t$ only if slices are independent; coupling adds a coordination term that grows with the number of slices simultaneously in flight, which is why parallelism beyond two or three slices often slows the programme. Dual-run cost is the integral of running both sides, so every month of slice slippage costs the full dual-run rate, not a fraction.

### Second example: a hospital group's application portfolio

Hypothetical: a hospital group must exit its data centre in $24$ months and assesses three systems. The rostering application: refactor extra effort $\Delta E = $ USD 380k, run saving $\Delta r = $ USD 40k/yr, velocity value $v = $ USD 25k/yr, so $H^{*} = 380/65 \approx 5.8$ years — rehost it. The patient-portal: $\Delta E = $ USD 520k, $\Delta r = $ USD 90k/yr from elasticity, $v = $ USD 160k/yr from release velocity on a differentiating product, $H^{*} \approx 2.1$ years — refactor, but slice it strangler-style so the exit deadline is not hostage. The billing engine: licence terms make cloud cores cost USD 210k/yr more unless replatformed onto a managed database, flipping $\Delta r$ negative for pure rehost; replatform effort USD 140k with saving USD 120k/yr gives $H^{*} \approx 1.2$ years. Sensitivity: if velocity value for the portal is really USD 60k/yr because releases are gated by clinical approval anyway, $H^{*}$ stretches to $3.5$ years and replatform-then-refactor-later wins; if dual-run for the portal slips six months at USD 28k/month, that is USD 168k added to $\Delta E$, moving $H^{*}$ to about $2.8$ years. Velocity value is the softest number in the room and the one that flips decisions, so evidence it from release history.

### Migration traps with teeth

Change data capture lag during cutover weekends turns a planned four-hour window into an open-ended one. Shadow-traffic comparison that checks status codes but not monetary totals misses rounding and tax-rule divergences. Rehosted systems keep on-premises assumptions: static IPs, licence dongles, batch jobs expecting local file shares. Wave plans that move applications without their integration partners create temporary interfaces that become permanent. Retire candidates turn out to feed one quarterly regulatory report. Refactor slices that share a database with the monolith indefinitely are a distributed monolith, not progress.

### Decision rules

- If $H^{*}$ exceeds the facility-exit horizon, then rehost or replatform now and schedule refactor as a separate, later decision.
- If velocity value $v$ is asserted without release-frequency evidence, then halve it and re-run the comparison before approving refactor.
- If dual-run has no funded end date, then do not start the wave; open-ended dual-run is the most expensive pattern.
- If a strangler slice shares write access to legacy tables after cutover, then it is not cut over; enforce single-writer per capability.
- If licence cost on cloud shapes is unverified, then block the wave plan until the vendor confirms terms in writing.

### Sources

- [AWS migration strategies prescriptive guidance](https://docs.aws.amazon.com/prescriptive-guidance/latest/strategy-migration/migration-strategies.html)
- [Microsoft Azure Migrate overview](https://learn.microsoft.com/en-us/azure/migrate/migrate-services-overview)

## Cheat sheet

- 7 Rs: retire, retain, rehost, relocate, replatform, repurchase, refactor.
- Refactor where change velocity pays; rehost where stability is the value.
- Strangler fig: facade + slice-by-slice replacement + CDC data sync + shadow checks.
- Budget dual-run explicitly with an end date.
- Right-size on the way in; check licences before the wave, not after.

## Primary sources


- AWS Documentation, Well-Architected Framework pillars (six pillars): https://docs.aws.amazon.com/wellarchitected/latest/framework/workloads.html
- AWS Documentation, What Is AWS Control Tower? (landing zone, controls, Account Factory): https://docs.aws.amazon.com/controltower/latest/userguide/what-is-control-tower.html
- Google Cloud Documentation, Landing zone design in Google Cloud: https://cloud.google.com/architecture/landing-zones

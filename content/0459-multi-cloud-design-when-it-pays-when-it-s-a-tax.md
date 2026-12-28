---
title: Multi-cloud design: when it pays, when it's a tax
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 459
---

## Definition

Multi-cloud design means running a workload, or a portfolio of workloads, across two or more public cloud providers as a deliberate architecture choice. It ranges from a weak form, different applications on different clouds, through active-passive disaster recovery across providers, to the strong form where the same service runs active-active on two clouds and traffic can shift between them. The decision is economic and organisational as much as technical: it buys negotiating leverage, regulatory placement options, and provider-outage insurance, and it charges for them in duplicated platform work, lowest-common-denominator services, data movement, and split expertise.

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           |     when it pays, when it's a tax      |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

Multi-cloud is insurance, and like insurance it looks wasteful until the day it pays out. The premium is not the second cloud bill; it is the permanent tax of building everything twice: identity, networking, observability, deployment pipelines, and on-call fluency in two control planes. Teams often buy this insurance against a provider outage, then discover their real outages come from their own deployments, which now exist in two variants. The honest question is which specific risk the second cloud removes, and whether that risk is worth a permanent 20-40% platform overhead, a commonly observed range in hypothetical planning estimates.

## How it works / Formal theory

Start by naming the driver, because each driver implies a different architecture. Provider-outage survival needs the strong form with replicated data and tested traffic shifting. Regulatory or customer requirements may only need placement choice per customer or region. Acquisition inheritance needs integration, not duplication. Negotiating leverage may need only a credible exit, which is portability work rather than live multi-cloud. Best-of-breed services, such as a particular model or data service, need integration across a boundary with egress costs priced in.

The cost model must include the tax explicitly:

```text
multi_cloud_cost = duplicated_platform_team + dual_tooling + egress_between_clouds
                 + lowest_common_denominator_opportunity_cost + dual_on_call_training
benefit          = P(provider_event) x loss_avoided + leverage_savings + revenue_unlocked
adopt if benefit > multi_cloud_cost over the planning horizon, with named numbers
```

Data gravity dominates the strong form: stateful tiers need cross-cloud replication with conflict handling, and every byte crossing between clouds pays egress and latency. Stateless tiers are comparatively easy to duplicate behind global DNS or anycast. Identity federation, a single observability plane, and infrastructure as code with provider-specific modules under a common interface are the usual control points. Kubernetes and OpenTelemetry reduce, but do not eliminate, the differences: storage classes, load-balancer behaviour, IAM semantics, and managed-service quirks still leak through.

## Worked example

Hypothetical: a SaaS company considers active-active across two clouds after a provider outage cost it an estimated $400k in credits and churn. If such an event is expected once in five years, the annualised benefit is about $80k plus negotiation value. The duplicated platform work is estimated at 1.5 extra engineers, roughly $300k per year fully loaded, plus dual tooling and egress. The maths says no. Instead the company invests in multi-region within one cloud, portable infrastructure as code, and a rehearsed restore into the second cloud from backups, cutting recovery from days to hours at a fraction of the premium. Contrast a hypothetical bank whose regulator requires an exit plan with demonstrated operation outside its primary provider: there the benefit is licence-to-operate, and the tax is simply the cost of doing business.

## Comparisons & trade-offs

| Strategy | Outage protection | Platform tax | Data problem |
|---|---|---|---|
| Single cloud, multi-region | AZ and region failures | Lowest | Managed replication |
| Single cloud + portable exit plan | Provider failure, slow recovery | Low-medium | Restore from backups/exports |
| Multi-cloud active-passive | Provider failure, faster recovery | Medium | Async replication, warm standby cost |
| Multi-cloud active-active | Provider failure, minimal interruption | Highest | Cross-cloud consistency and egress |
| Different apps per cloud | None per app | Medium, split skills | Integration boundaries only |

The middle options capture most of the risk reduction. Active-active across providers is justified mainly when minutes of provider-level downtime cost more than the standing tax, or regulation demands it.

## Failure modes & traps

- Lowest-common-denominator design that forfeits the managed services that made cloud attractive, while still paying two bills.
- Two clouds, one failure: shared DNS, identity provider, CI system, or a single deployment pipeline becomes the real single point of failure.
- Untested failover: the secondary cloud has stale data, expired certificates, and quotas at default levels.
- Egress surprise: chatty cross-cloud replication and analytics quietly become a top-three bill line.
- Split-brain writes during a partition between clouds, with no conflict-resolution rule decided in advance.
- Skills dilution: on-call engineers fluent in neither cloud's failure modes at 3 a.m.

## Interview follow-ups

**Q: When does multi-cloud pay?** A: When a named driver, regulation, customer placement, provider-outage loss, or acquisition, has quantified value above the duplicated platform tax; otherwise multi-region plus a portable exit usually wins.

**Q: What is hardest to duplicate across clouds?** A: Stateful data with consistency requirements, identity semantics, and operational fluency. Stateless compute behind DNS is the easy part.

**Q: How do you keep an exit credible without running two clouds?** A: Infrastructure as code, open formats for data export, containerised workloads, rehearsed restore into the alternate cloud, and contractual egress terms negotiated in advance.

**Q: Where does egress bite?** A: Cross-cloud replication, backups, analytics scans, and model traffic; price bytes moved per month in the design, not after the first bill.

**Q: Active-active across providers: what consistency model?** A: Usually eventual with conflict rules per entity, or single-writer per partition with writer placement per region; strong consistency across clouds pays intercontinental latency on every write.

## Deep dive — derivations, edge cases and decision rules

### Break-even probability for the second cloud

Strip the decision to its insurance core. Let $T$ be the annual multi-cloud tax (duplicated platform engineers, tooling, egress, training), $L$ the loss from a provider-level event that multi-cloud would actually avert, and $p$ the annual probability of such an event. Ignoring leverage and revenue terms, adoption breaks even at

$$p^{*} = \frac{T}{L}$$

The discipline is in $L$: it is not total outage loss, only the slice the second cloud removes. If most historical downtime came from bad deploys, expired certificates and data corruption — faults that replicate faithfully to both clouds — then $L$ may be a fifth of headline outage cost, and $p^{*}$ rises fivefold. Egress deserves its own line because it scales with success: cross-cloud replication of a dataset with daily change $\Delta$ costs roughly $365 \cdot \Delta \cdot c_e$ annually at egress price $c_e$ per GB, so a $400$ GB daily change at USD 0.08/GB is about USD 11.7k per year, but analytics scans reading $30$ TB monthly across the boundary cost USD 28.8k and grow with the data, not with the architecture diagram.

### Second example: a payments processor weighs active-passive across providers

Hypothetical: a payments processor estimates $T = $ USD 520k per year (two platform engineers partially duplicated, dual observability and security tooling, egress, on-call training). A provider-region event costs USD 1.4M in credits and churn, but postmortems attribute only $35\%$ of past downtime to provider causes, so avertable $L \approx $ USD 490k and $p^{*} = 520/490 \approx 1.06$ — the insurance cannot pay even if the event happens yearly. Adding negotiating leverage worth USD 150k annually at contract renewal lowers effective $T$ to USD 370k and $p^{*}$ to $0.76$, still implausible. Sensitivity: if a regulator imposes USD 4M penalties for provider-concentration failure, $L$ becomes USD 4.49M and $p^{*}$ drops to $0.12$, at which point active-passive is clearly justified; if the tax can be cut to USD 260k by running the secondary as a cold restore target rather than warm standby, $p^{*}$ falls to $0.53$ on outage maths alone and the exit-credibility argument may carry it. The numbers show why identical architectures are rational for a bank and wasteful for a SaaS firm.

### Where the tax hides

Identity federation and policy parity consume more effort than compute duplication; every guardrail must be expressed twice and tested twice. Managed-service features adopted casually in one cloud — a queue's ordering guarantee, a database's failover semantics — become exit blockers discovered during the incident. On-call runbooks diverge, so the secondary cloud is operated by whoever remembers it. Commitments split across two providers reach discount tiers more slowly in both. Data-residency evidence must be produced per provider, doubling audit surface. A single CI system or DNS provider quietly reintroduces the shared fate the spend was meant to remove. Contract terms matter as much as architecture here: egress waivers and termination assistance negotiated before signing are worth more than any portability layer added afterwards. Renewal dates on the two providers should be staggered so leverage exists at least once a year.

### Decision rules

- If $p^{*}$ exceeds $0.3$ on outage maths alone, then require a named regulatory, customer or leverage term to proceed.
- If avertable loss $L$ cannot be separated from self-inflicted downtime in postmortems, then fix deploy safety before buying a second cloud.
- If cross-cloud egress would exceed $10\%$ of the tax $T$, then re-architect data placement before signing anything.
- If the secondary has not served production traffic or a full restore in $6$ months, then classify it as an exit plan, not resilience.
- If splitting commitments forfeits a discount tier in both clouds, then add the forfeited discount to $T$ explicitly.

### Sources

- [Google Cloud partitioned multicloud pattern](https://docs.cloud.google.com/architecture/hybrid-multicloud-patterns-and-practices/partitioned-multicloud-pattern)
- [Google Cloud hybrid and multicloud architecture patterns](https://docs.cloud.google.com/architecture/hybrid-multicloud-patterns-and-practices/one-page-view)

## Cheat sheet

- Name the driver first: outage, regulation, placement, leverage, acquisition, best-of-breed.
- Tax = duplicated platform, tooling, egress, training, lost managed services.
- Multi-region + rehearsed exit captures most benefit at lowest premium.
- Data gravity and identity are the hard parts; stateless tiers duplicate easily.
- Untested secondary cloud is a hope, not a recovery plan.

## Primary sources


- AWS Documentation, Well-Architected Framework pillars (six pillars): https://docs.aws.amazon.com/wellarchitected/latest/framework/workloads.html
- AWS Documentation, What Is AWS Control Tower? (landing zone, controls, Account Factory): https://docs.aws.amazon.com/controltower/latest/userguide/what-is-control-tower.html
- Google Cloud Documentation, Landing zone design in Google Cloud: https://cloud.google.com/architecture/landing-zones

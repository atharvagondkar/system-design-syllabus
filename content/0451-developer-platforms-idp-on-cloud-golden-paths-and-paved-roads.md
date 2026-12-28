---
title: Developer platforms (IDP) on cloud: golden paths and paved roads
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 451
---
# Developer platforms (IDP) on cloud: golden paths and paved roads

> 18.4 IaC, CI/CD & release engineering · Priority P2

## Definition

An internal developer platform (IDP) provides paved-road self-service — service templates, environments, pipelines, observability — so product teams ship without each becoming cloud experts. Golden paths are the opinionated, supported routes through the platform; everything off-path is possible but unsupported, or blocked where risk demands.

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           |      golden paths and paved roads      |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

Platform engineering treats developers as customers and the platform as a product. The value is not abstraction for its own sake; it is collapsing the 40 decisions every new service needs (repo, CI, deploy, secrets, dashboards, alerts, ownership) into defaults that are secure and observable from commit one.

## How it works

Components of a credible IDP:
- **Service catalogue/portal**: Backstage (most common) or cloud-native portals; ownership, docs, API specs, scorecards (security, reliability, cost) per service.
- **Templates/scaffolding**: cookiecutter/Backstage templates generating repo, pipeline, IaC, dashboards, alerts, runbook skeleton — a new service deployable to staging in under an hour.
- **Environment self-service**: ephemeral preview environments per PR, shared staging with data seeding, production accounts/projects vended from the landing zone.
- **Golden-path runtime**: standard service shape (container on EKS/GKE/AKS or serverless containers), ingress, identity, secrets, config — platform-owned modules, versioned upgrades.
- **Observability defaults**: structured logging, RED metrics, tracing, SLO dashboards and alert templates wired automatically; on-call routing from catalogue ownership.
- **Guardrails**: policy checks in pipeline and admission, cost budgets per service, dependency/update automation (Renovate/Dependabot).

Team topology matters: a platform team with product management, roadmaps, support channels and adoption metrics — not a ticket queue of ex-ops engineers. Measure: time to first deploy, lead time, % services on golden path, developer satisfaction (surveys), toil tickets per month. Paved roads win by being easier than the alternative, not by mandate alone; mandates without usability create shadow platforms.

```
platform_value ≈ (services × decisions_automated × hours_saved) − platform_team_cost
adoption is the multiplier: an unused platform automates nothing
```

Cloud building blocks: account/project vending (Control Tower, project factory, ALZ), service catalogues (AWS Service Catalog, Azure managed apps), Backstage on any cloud, Crossplane/Kratix-style control planes for self-service resources with policy. Buy vs build: portals and scaffolding increasingly bought (humanitec/port-style platforms), golden-path modules built because they encode your architecture.

Scorecards make platform value visible without shaming: each service graded on ownership, SLOs, security posture, dependency freshness and cost hygiene, with the golden path automatically satisfying most criteria. Leadership reviews scorecard trends, not individual teams, and platform investment follows the lowest-scoring, highest-pain areas. Documentation is part of the product — task-based guides, runnable examples, office hours — because a platform nobody can learn is a platform nobody adopts. Deprecation policy completes the lifecycle: old path versions get migration windows, automated upgrade tooling and a published end-of-support date, so the estate does not fragment across five generations of template.

## Worked example

Hypothetical: 400 engineers, 150 services, new-service setup takes 3 weeks of tickets. IDP programme: Backstage catalogue with ownership scorecards; template creates repo + pipeline + Terraform service module + dashboards in 20 minutes; preview environments per PR; production vending from landing zone in a day. Six months: median time-to-first-staging-deploy 2 hours, 70% services on golden path, platform team of 6 supporting via office hours and docs, not tickets. The remaining 30% off-path services are named with reasons (GPU, legacy, vendor) — the platform roadmap attacks the top two reasons rather than mandating migration.

## Comparisons & trade-offs

| Approach | Strength | Risk | Fit |
|---|---|---|---|
| Backstage + built modules | Flexible, catalogue + templates | Assembly/maintenance effort | Mid-large engineering orgs |
| Commercial IDP platform | Fast time-to-value | Cost, abstraction leakage | Small platform teams |
| Cloud-native catalogues | Integrated governance | Cloud-specific, narrower UX | Single-cloud estates |
| Wiki + tickets (status quo) | No build cost | Slow, inconsistent, insecure defaults | Very small teams only |

## Failure modes & traps

Platform as mandate without usability, breeding shadow infrastructure; templates that generate code nobody can upgrade (template drift across 150 repos); catalogue data rotting because ownership is not enforced; platform team measured on features shipped instead of developer outcomes; golden path so rigid that legitimate needs (GPU, stateful, edge) have no supported route; building a portal before fixing pipelines and environments underneath.

## Interview follow-ups

**Q: How do you drive adoption without mandates?** A: Make the paved road measurably faster (time-to-deploy), migrate teams with pairing, publish scorecards, let off-path teams feel their own toil.

**Q: Template upgrades across services?** A: Platform modules versioned and consumed as dependencies, automated upgrade PRs, compatibility windows — never copy-pasted scaffolding as the long-term mechanism.

**Q: Platform team size?** A: Roughly 5–10% of engineering as a planning heuristic, adjusted by scope; underfunded platforms become ticket queues.

**Q: Build vs buy portal?** A: Buy commodity catalogue/scaffolding if team is small; build the golden-path modules and guardrails that encode your architecture and compliance.

**Q: Success metrics?** A: Lead time, deployment frequency, time-to-first-deploy, golden-path adoption, developer satisfaction, incident rate on vs off path.

## Deep dive — derivations, edge cases and decision rules

### Break-even adoption, derived rather than asserted

Treat the platform as a fixed-cost asset whose return scales with the share of services actually on the paved road. Let $F$ be annual platform cost (team, tooling, licences), $N$ the service count, $a$ the adoption fraction, $s$ the engineer-hours saved per adopted service per year across provisioning, upgrades, audits and incident toil, and $w$ the loaded hourly cost. Net value is

$$V(a) = a \cdot N \cdot s \cdot w - F, \qquad a^{*} = \frac{F}{N \cdot s \cdot w}$$

where $a^{*}$ is break-even adoption. The derivation exposes the usual planning error: quoting $s$ from a pilot of enthusiastic teams, then assuming $a \approx 1$. Both inputs are endogenous — $s$ falls as reluctant, atypical services are forced on, and $a$ stalls where the path fits poorly. A second mechanism is queueing at the platform team itself: if $ \lambda$ requests per week arrive for path exceptions and each takes $1/\mu$ weeks of platform effort, utilisation $\rho = \lambda/\mu$ above roughly $0.8$ makes exception lead time explode nonlinearly, which teams experience as "the platform is slow" and route around. Staffing the exception queue is therefore part of capacity planning, not an afterthought.

### Second example: a 60-service fintech, sensitivity on adoption

Hypothetical: a payments firm runs $N = 60$ services, platform team of four costing USD 720k per year fully loaded plus USD 80k tooling, so $F = 800$k. Measured savings are $s = 140$ hours per service-year (environment requests, base-image patching, audit evidence, dashboard upkeep) at $w = $ USD 95 per hour, worth USD 13.3k per adopted service. Break-even is $a^{*} = 800 / (60 \times 13.3) \approx 1.00$ — the platform only just pays for itself at full adoption, a red flag the original business case, which assumed 200 services, concealed. Sensitivity: if template automation raises $s$ to 220 hours by absorbing certificate rotation and dependency upgrades, $a^{*}$ drops to $0.64$, comfortably reachable; if adoption plateaus at $0.55$ because 27 services need GPU or vendor runtimes, value is $0.55 \times 60 \times 13.3 - 800 \approx -$USD 361k per year, and the correct move is shrinking $F$ (buy the portal, keep two engineers on modules) rather than mandating migration. Note the asymmetry: $V$ is linear in $a$ but $s$ is not, since the last services onboarded are precisely the awkward ones.

### Where paved roads crack

Template generation without a module-dependency mechanism freezes each service at its birth version, so a critical base-image fix becomes 60 manual pull requests. Scorecards gamed by owners marking themselves compliant destroy the signal leadership reviews. Preview environments per pull request can quietly become the largest non-production cost line if they lack TTLs and shared data fixtures. A golden path that pins one runtime version forces big-bang upgrades across the estate. Catalogue ownership data decays when reorganisations are not wired into it, misrouting pages during incidents. Finally, measuring deployment frequency alone rewards trivial changes; pair it with change-failure rate per path version.

### Decision rules

- If projected $a^{*}$ exceeds $0.7$ under conservative $s$, then buy commodity portal/scaffolding and build only modules encoding your compliance rules.
- If exception-queue utilisation $\rho$ stays above $0.8$ for a quarter, then either staff up or widen the path; do not tighten mandates.
- If a service class exceeds $15\%$ of the estate and cannot use the path, then fund a second supported path instead of permanent exceptions.
- If median time-to-first-deploy exceeds one working day, then fix vending and identity before adding catalogue features.
- If a path version is more than two majors behind on over $20\%$ of services, then ship automated upgrade pull requests before releasing new features.

### Sources

- [AWS Control Tower Account Factory documentation](https://docs.aws.amazon.com/controltower/latest/userguide/account-factory.html)
- [Microsoft Azure landing zone design areas](https://learn.microsoft.com/en-us/azure/cloud-adoption-framework/ready/landing-zone/)

## Cheat sheet

- IDP = catalogue + templates + environments + golden-path runtime + observability defaults.
- Paved roads win on usability; mandates alone create shadow platforms.
- Templates generate dependencies on versioned modules, not frozen copies.
- Measure developer outcomes: lead time, adoption, satisfaction.
- Platform team run as product team with roadmap and support model.

## Primary sources


- AWS Documentation, What Is AWS Control Tower? (landing zone, controls, Account Factory): https://docs.aws.amazon.com/controltower/latest/userguide/what-is-control-tower.html
- Google Cloud Documentation, Landing zone design in Google Cloud: https://cloud.google.com/architecture/landing-zones
- Microsoft Learn, Comparing AKS with other Azure container options (AKS Automatic, Container Apps, Functions): https://learn.microsoft.com/en-us/azure/aks/compare-container-options-with-aks

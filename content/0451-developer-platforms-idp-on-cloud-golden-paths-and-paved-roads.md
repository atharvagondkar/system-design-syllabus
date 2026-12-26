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

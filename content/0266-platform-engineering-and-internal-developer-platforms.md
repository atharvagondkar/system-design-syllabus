---
title: Platform engineering and internal developer platforms
group: 13 · Architecture patterns
order: 266
---
# Platform engineering and internal developer platforms

## Definition
Platform engineering builds an internal developer platform (IDP): paved-road tooling, templates, and self-service abstractions that let product teams ship and operate services without each reinventing deployment, observability, security, and infrastructure. The platform is a product whose customers are engineers, measured by developer experience and delivery metrics (lead time, deployment frequency, change failure rate — DORA) rather than ticket throughput. It emerges when microservices/cloud complexity exceeds what product teams can each carry, and the alternative — a central ops team as bottleneck or every team hand-rolling infrastructure — starts costing more than the platform.

## Intuition
The pattern: a company adopts microservices and Kubernetes, and suddenly every product team needs expertise in networking, secrets, autoscaling, tracing, and cost control just to ship a feature. Cognitive load explodes. Platform engineering responds with golden paths: `create service` scaffolds repo, pipeline, dashboards, alerts, and compliant infrastructure; the paved road is the easiest road, and leaving it is possible but owned. The platform team's job is leverage — one good abstraction serving fifty teams.

## Diagram

```
[Developers] --> [Internal platform: paved roads, templates, portal]
                        |
                        v
              [Golden-path deploys, observability, guardrails]
```

## How it works / Formal theory
**Components.** (1) Service catalogue/templates (Backstage-style developer portal): discover services, owners, docs, scorecards. (2) Scaffolding/golden paths: opinionated templates for common service types (API, worker, frontend) with CI/CD, observability, security scanning baked in. (3) Self-service infrastructure: declarative provisioning (Terraform modules, Crossplane, platform APIs) for databases, queues, caches with guardrails — quotas, encryption, backup defaults — instead of tickets. (4) Deployment platform: progressive delivery, feature flags, environment management. (5) Observability defaults: RED dashboards, alerts, tracing, log pipelines generated per service. (6) Policy as code: security/compliance checks in pipelines and admission controllers, paved into templates rather than audited after. (7) Cost visibility per service/team.

**Product discipline.** Treat developers as customers: user research, roadmaps, SLAs/support for the platform, adoption metrics, and escape hatches. Mandated platforms that are worse than DIY get routed around; the paved road must win on merit. Team topologies framing: platform team as internal product team, product teams as stream-aligned, with clear interaction modes. Measure outcomes: DORA metrics, time-to-first-deploy for a new service (target: under a day, ideally under an hour), percentage of services on golden paths, platform NPS, toil hours removed.

**Failure modes.** Building a platform nobody asked for (resume-driven abstraction), over-generalising before patterns repeat (rule of three: abstract after the third concrete case), platform as gatekeeper/ticket queue with new branding, and underinvesting in docs/support so adoption stalls. Small companies rarely need a platform team; a few shared templates and a cloud PaaS suffice until team count and service count make duplication the dominant cost.

## Worked example
Hypothetical: a 300-engineer company, 40 product teams, 220 services. Before platform: new service setup takes 2–3 weeks of tickets and copy-paste; each team maintains bespoke pipelines; security finds 30% of services missing tracing and log redaction. Platform team of 6 builds golden-path templates, self-service database/queue provisioning with guardrails, generated dashboards/alerts, and a Backstage catalogue with scorecards. Twelve months on: time-to-first-production-deploy under 4 hours, 85% of services on golden paths, change failure rate down from 18% to 9% (progressive delivery defaults), audit evidence generated from platform metadata instead of spreadsheet archaeology. Cost: 6 engineers; return measured in lead time and incident/audit load across 40 teams. Numbers illustrative; the leverage ratio — small platform team, many product teams — is the economic argument, and it only holds if adoption is voluntary-but-obvious.

## Comparisons & trade-offs
| Approach | Developer experience | Consistency/compliance | Cost | Fits |
|---|---|---|---|---|
| DIY per team | Full freedom, full burden | Divergent, audit pain | Duplicated effort × teams | Very small orgs |
| Central ops ticket queue | Slow, bottlenecked | Consistent | Ops team scales linearly | Regulated, slow change |
| PaaS (Heroku/Cloud Run/App Engine) | Excellent for standard apps | Provider-shaped | Per-unit premium, limits | Startups, standard workloads |
| Internal developer platform | Golden paths + escape hatches | Paved-in guardrails | Platform team investment | Many teams/services, custom needs |
| Platform + PaaS hybrid | Best of both | Guardrails at seams | Moderate | Most scaling orgs |

## Failure modes & traps
- **Platform as mandate without merit**: teams route around a paved road slower than DIY.
- **Abstracting before patterns repeat** — building for imagined services instead of the third real one.
- **Ticket queue rebranded as platform**: self-service is the point; humans in the loop for routine provisioning defeats it.
- **No product management**: no user research, adoption metrics, or support SLA for internal customers.
- **Golden paths without escape hatches**, forcing unusual workloads into ill-fitting templates or shadow infrastructure.
- **Measuring platform output** (features shipped) instead of developer outcomes (lead time, DORA, time-to-first-deploy).

## Interview follow-ups
**Q: When does a company need platform engineering?** A: When many teams/services duplicate infrastructure work and cognitive load slows delivery — typically dozens of teams/services. Before that, PaaS and shared templates are cheaper leverage.

**Q: Golden path versus mandate?** A: Make the paved road fastest and safest so adoption is voluntary; mandate only where compliance/security truly requires, with the platform making compliance the default rather than extra work.

**Q: How do you measure platform success?** A: Developer outcomes: DORA metrics, time-to-first-deploy, golden-path adoption, platform NPS, toil removed — not platform features shipped or tickets closed.

**Q: Build IDP or buy PaaS?** A: Buy for standard workloads and small scale; build the thin platform layer where your guardrails, scale, or differentiation demand it. Most orgs hybridise: PaaS underneath, golden paths on top.

**Q: What goes in a golden-path template?** A: Repo scaffold, CI/CD with security scanning, deployment with progressive delivery, generated RED dashboards/alerts/tracing/logging, secrets and config wiring, cost tags, and catalogue registration — production-ready by construction.

## Cheat sheet
- IDP = paved roads: templates, self-service infra with guardrails, catalogue (Backstage), generated observability.
- Platform is a product: internal customers, adoption metrics, support SLA, escape hatches.
- Measure DORA + time-to-first-deploy + golden-path adoption, not tickets closed.
- Abstract after the third concrete case; mandate only for compliance, make compliance default.
- Small orgs: PaaS + templates first; platform team when duplication dominates cost.

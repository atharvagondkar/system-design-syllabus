---
title: Chaos engineering and game days
group: 10 · Reliability & SRE
order: 202
---
# Chaos engineering and game days

## Definition

Chaos engineering is the disciplined practice of injecting controlled failures — killing instances, adding latency, partitioning networks, filling disks — into a system to verify it behaves as designed under stress. Game days are its scheduled, team-based form: a planned exercise with a hypothesis, blast-radius limits, observers, and a rollback plan, often rehearsing incident response as much as technology. The point is not breaking things for sport; it is converting unknown failure behaviour into known, tested behaviour before an unplanned outage runs the experiment at the worst possible time.

## Intuition

Every redundancy claim is a hypothesis until exercised: the standby promotes, the breaker opens, the queue absorbs the spike. Chaos practice is fire drills for distributed systems — you would rather learn the alarm is broken during a drill than during a fire. The discipline is in the controls: steady-state hypothesis first, smallest blast radius that tests it, automatic abort conditions, and a fix-it follow-through, otherwise it is just vandalism with a dashboard.

## Diagram

```
[Hypothesis: SLI holds] --> [Inject fault: kill/latency/partition]
        ^                            | blast radius + abort trigger
        +---- observe SLI, fix gaps -+
```

## How it works / Formal theory

A well-formed experiment states steady state in user terms (checkout success rate, p99 latency), a hypothesis ('losing one AZ keeps success ≥99.9% with p99 < 800 ms'), the fault injected, blast radius (one instance, one AZ, 1% of traffic), duration, and abort triggers tied to SLO burn. Tooling ranges from Netflix's Chaos Monkey lineage (random instance termination) and fault-injection proxies adding latency/errors, to cloud-native services (AWS Fault Injection Service, Azure Chaos Studio, GCP equivalents) and Kubernetes chaos operators. Experiments graduate: staging first, then production during business hours with the team watching, then automated continuous chaos for mature systems.

```
experiment = hypothesis + fault + blast_radius + abort_condition + observation
steady state: SLI before ≈ SLI during (within agreed tolerance)
abort if: error-budget burn > threshold or core SLI breaches floor
```

Game days add the human system: paging paths, runbooks, dashboards, comms templates, and decision-making under ambiguity, often with a facilitator injecting twists. Findings become engineering work with owners and deadlines; an experiment that reveals a broken failover and produces no fix has only documented the next outage. Metrics to track: experiments run, hypotheses falsified, time-to-detect and time-to-mitigate during exercises, and repeat findings.

Safety rules are non-negotiable: never experiment on a system already degraded, exclude known-fragile paths until fixed, keep a human kill switch, and communicate to support and stakeholders. Start where failure is cheap and confidence is high; earn the right to bigger blasts.

## Worked example

Hypothetical: a team hypothesises that losing its primary cache cluster degrades p99 from 200 ms to under 600 ms with no error-rate change, because the database can absorb read load briefly. The game day drains the cache in one region at 11:00 on a Tuesday with abort set at 1% errors. Result: p99 hits 2.4 s and database CPU saturates — the hypothesis is falsified, revealing that cache-aside stampedes multiply database reads. Fixes follow: request coalescing, stale-while-revalidate, and a load-shedding tier for non-essential reads. Re-running the experiment a month later passes. That falsification, bought cheaply on a Tuesday, is the entire return on investment.

Experiment selection should follow incident history and architectural change: the failure modes that recently hurt, the new dependency just added, and the redundancy claim nobody has verified are the highest-value targets. Track hypothesis falsification rate as a health signal — a programme whose experiments always pass is either testing trivia or defining steady state too loosely to learn anything. Mature teams also chaos-test the observability stack itself, confirming that alerts fire, dashboards show the fault, and paging reaches a human within the detection budget the SLO assumes.

## Comparisons & trade-offs

| Option | Strengths | Costs / when it loses |
|---|---|---|
| Chaos Monkey-style random termination | Continuous proof instances are disposable; no ceremony | Only tests instance loss; surprises teams without guardrails |
| Planned game days | Tests humans + tech; safe, observable, teachable | Infrequent; participants behave better than at 3 a.m. |
| Fault injection in staging | Safe, repeatable, good for CI gates | Staging rarely matches production scale, data, or config drift |
| Continuous automated chaos in prod | Highest confidence; regression-proof | Requires mature SLOs, abort automation, and organisational trust |

## Failure modes & traps

- Injecting faults with no hypothesis or steady-state metric, producing breakage but no knowledge.
- Blast radius too large too early — first experiment takes down a region and the programme loses organisational permission permanently.
- No abort condition or kill switch, so a learning exercise becomes a real incident with customers.
- Running chaos on an already-degraded system or during peak events, confounding results and risking real harm.
- Findings documented but never fixed, so the same falsified hypothesis recurs every quarter.
- Only killing instances, never testing latency, partitions, clock skew, dependency slowness, or bad deploys — the failures that actually hurt.

## Interview follow-ups

**Q1. Why experiment in production at all?** Staging diverges in scale, data, config, and traffic shape; production is the only environment whose failure behaviour you actually need to know.

**Q2. What makes an experiment safe?** Small blast radius, steady-state hypothesis, SLO-based abort triggers, human kill switch, business-hours execution, and stakeholder communication.

**Q3. Chaos engineering vs load testing?** Load tests ask how much traffic the system handles; chaos asks how it behaves when components fail at normal traffic. Both are needed.

**Q4. What is the deliverable of a game day?** Falsified or confirmed hypotheses plus owned, dated fixes — and rehearsed incident roles, not just technical findings.

## Cheat sheet

- Experiment = hypothesis + fault + blast radius + abort + observation.
- Steady state defined by SLIs; abort on error-budget burn.
- Graduate: staging → prod game days → continuous automated chaos.
- Test latency/partitions/dependency failure, not only instance death.
- Findings without owners and deadlines are just documented future outages.

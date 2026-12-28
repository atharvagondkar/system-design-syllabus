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

## Deep dive — derivations, edge cases and decision rules

A chaos experiment is a statistical claim, and sizing it is a power calculation. To detect that an injected fault moves an error rate from baseline $p_0$ to $p_1$, the observation window needs enough events that sampling noise $\sqrt{p(1-p)/N}$ is smaller than the effect $|p_1-p_0|$. For rare errors this is brutal: distinguishing 0.1% from 0.2% errors needs on the order of tens of thousands of requests in each condition, so a five-minute experiment on a low-traffic service proves little either way. Blast radius has the complementary equation: expected user harm is roughly traffic share exposed times duration times excess error rate, and that product should be budgeted against the error budget before the experiment starts. If an experiment may burn at most, say, 5% of monthly budget in the worst case, that bound determines combinations of exposure and duration. Abort triggers convert the bound from hope to mechanism, but only if the abort signal is faster than the harm: an alert evaluating over ten minutes cannot protect a two-minute experiment.

$$
N \gtrsim \frac{p(1-p)}{(p_1-p_0)^2}, \qquad
harm \approx share \times duration \times \Delta e \times \lambda, \qquad
burn_{exp} \le budget\ allowance
$$

Steady-state metrics should be user-facing ratios, because internal metrics can look calm while users suffer, or alarming while users are fine. Control versus experimental comparison matters when traffic is non-stationary: running the fault on one AZ while another serves as control separates the fault's effect from the lunch peak arriving mid-experiment. Without that, teams attribute ordinary variation to the fault or, worse, miss real damage hidden by falling traffic.

**Second hypothetical example.** Hypothetical: a search service handles 5,000 requests/s with baseline error rate 0.05%. A game day kills one of four AZs, exposing roughly 25% of traffic to rebalancing for 20 minutes. If the hypothesis fails and errors rise to 1% on the affected share, excess failures are about $0.25 \times 5000 \times 1200 \times 0.0095 \approx 14{,}250$ requests. Against a monthly budget at 99.95% SLO — about $5000 \times 2.6\text{M s} \times 0.0005 \approx 6.5$ million — that is roughly 0.2% of budget, cheap insurance. Sensitivity: if exposure doubles to 50% and duration doubles to 40 minutes, worst-case harm quadruples to about 57,000 failures, still small here, but on a service with one-tenth the traffic the same experiment yields too few events to measure the effect precisely. Halving duration to 10 minutes halves harm but may end before autoscaling and connection draining finish, testing only the transient.

Further edge cases: experiments interacting with real incidents, where the correct move is immediate abort and the team must not debate attribution; fault injection that leaves residue, such as clock skew, filled disks, or revoked credentials not restored; chaos tooling with broader permissions than the team realises, able to affect shared infrastructure; and experiments on stateful systems where killing a node triggers expensive rebalancing that outlasts the experiment window. Organisational edge cases matter too: support teams not briefed will escalate experiment symptoms as incidents, and customers with contractual error credits may need exclusion. A subtler failure is hypothesis gaming — defining steady state so loosely that nothing can falsify it, producing comforting green reports.

Decision rules: if the measurable effect is smaller than sampling noise at your traffic level, then lengthen the window, increase exposure, or choose a louder metric, because an underpowered experiment teaches nothing. If worst-case burn exceeds the agreed budget allowance, then shrink blast radius or duration before running, because learning must be bought within budget. If abort automation is slower than harm accumulation, then add a human kill switch with authority to stop without discussion. If the same hypothesis passes repeatedly, then escalate fault severity or combine faults, because confidence should be spent on harder questions. If findings lack owners and deadlines, then stop running new experiments until fixes land, because documented fragility without repair is theatre.

### Sources

- [Principles of Chaos Engineering](https://principlesofchaos.org/)
- [AWS Fault Injection Service user guide](https://docs.aws.amazon.com/fis/latest/userguide/what-is.html)

## Cheat sheet

- Experiment = hypothesis + fault + blast radius + abort + observation.
- Steady state defined by SLIs; abort on error-budget burn.
- Graduate: staging → prod game days → continuous automated chaos.
- Test latency/partitions/dependency failure, not only instance death.
- Findings without owners and deadlines are just documented future outages.

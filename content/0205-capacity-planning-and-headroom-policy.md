---
title: Capacity planning and headroom policy
group: 10 · Reliability & SRE
order: 205
---
# Capacity planning and headroom policy

## Definition

Capacity planning forecasts the compute, storage, bandwidth, and dependency quota a system needs for expected demand, including peaks and growth, and provisions it with deliberate headroom. Headroom policy states how much spare capacity to hold above forecast peak — to absorb spikes, instance or AZ loss, deploys, and forecast error — and what utilisation targets trigger scaling or procurement. It balances two failure modes: too little capacity turns success into an outage, while too much quietly burns money that could fund reliability work elsewhere.

## Intuition

Capacity is insurance priced per month, and headroom is the deductible decision. A fleet running at 95% utilisation is efficient right up until one AZ fails or a marketing campaign works, at which point it is a cascade waiting for a trigger. The planning question is never 'what is average load?' but 'what is the worst credible hour, what breaks first, and how long does it take to get more?' Lead time converts forecasting from arithmetic into risk management.

## Diagram

```
[Forecast peak] --> [Instances = peak / per-instance-at-SLO]
                          |  + headroom: survive AZ loss (<=67% util)
                          v
                    [Quota + lead-time check] --> [Provision]
```

## How it works / Formal theory

Forecast from demand drivers, not just trend lines: users, requests per user, seasonality, launches, marketing events, and growth rate, modelled per resource because bottlenecks differ — CPU, memory, IOPS, network, connection counts, third-party quotas. Load testing establishes per-instance capacity at the latency SLO (the knee of the curve where queueing explodes), giving units to plan in.

```
instances_needed = peak_rps / rps_per_instance_at_SLO × (1 + headroom)
survive AZ loss: capacity with 1 of 3 AZs gone ≥ peak → run ≤ 67% normally
utilisation target often 50–70% at peak for latency-sensitive tiers
```

Headroom policy tiers by criticality: payment paths hold N+2 or AZ-loss headroom year-round; batch tiers run hot and queue. Autoscaling covers diurnal shape but has lag and account limits, so planned capacity must cover the base and pre-scale for known events. Quotas — cloud service limits, API rate limits, IP addresses, database connections — are capacity too and fail just as hard; they need inventory and advance increases.

Review cadence closes the loop: compare forecast to actual monthly, track saturation signals (utilisation, queue depth, throttling events), and tie procurement or reservation purchases to confidence. Cost optimisation (reserved instances, spot, rightsizing) applies to the predictable base, never to the headroom that exists for the worst hour.

## Worked example

Hypothetical: an API peaks at 30,000 rps; load tests show one instance sustains 500 rps within p99 SLO, so raw need is 60 instances. Policy requires surviving one of three AZs failing at peak: capacity in two AZs must cover 30,000 rps, meaning 90 instances provisioned, running at ~67% at peak. A campaign expected to add 40% traffic needs 126 instances or pre-scaling plus a quota check — the cloud account limit is 100 instances, discovered in planning rather than during the campaign. The headroom looks like waste on a utilisation dashboard and is, in fact, the reason an AZ event during the campaign is a non-story.

Forecasting should present ranges with confidence, not single numbers: base, expected, and surge scenarios tied to explicit assumptions about growth and events, so leadership sees what each capacity purchase insures against. Unit economics belong in the same review — cost per thousand requests, per active user, per transaction — because capacity planning that ignores unit cost drifts into gold-plating, while cost cutting that ignores saturation signals drifts into outages. The monthly forecast-versus-actual comparison is where both errors get caught early.

## Comparisons & trade-offs

| Option | Strengths | Costs / when it loses |
|---|---|---|
| Run hot (~90% utilisation) | Lowest unit cost; dashboards look efficient | No absorption for spikes/AZ loss; queueing latency explodes near saturation |
| N+1 / AZ-loss headroom | Survives common failures at peak without degradation | ~33–50% spare capacity cost depending on topology |
| Autoscale-only, minimal base | Pays for shape of demand; less idle capacity | Scaling lag, quota limits, cold starts during sudden spikes |
| Pre-provisioned peak + reservations | Predictable cost and capacity for known events | Over-provisioning risk if forecast is wrong; commitment lock-in |

## Failure modes & traps

- Planning to average load instead of peak, guaranteeing saturation every day at the same hour.
- Forgetting quotas and limits — instance caps, API rate limits, connection ceilings — which fail as hard as missing servers.
- Per-instance capacity guessed from CPU percentages instead of load-tested rps at the latency SLO.
- Headroom consumed by cost optimisation drives that treat spare capacity as waste rather than insurance.
- Autoscaling assumed instant, so a step-change spike saturates the fleet during the minutes scaling takes.
- Single-resource planning: plenty of CPU while database connections, IOPS, or egress bandwidth is the actual ceiling.

## Interview follow-ups

**Q1. How much headroom is right?** Enough to survive the failure you claim to tolerate at peak — AZ loss in a 3-AZ design implies ≤67% peak utilisation — tiered by journey criticality.

**Q2. How do you find per-instance capacity?** Load test to the latency SLO knee; plan in rps-per-instance at SLO, not CPU percent.

**Q3. What besides servers counts as capacity?** Database connections and IOPS, network egress, third-party quotas, cloud account limits, IP space, and on-call attention.

**Q4. When do reservations make sense?** For the predictable base load with high forecast confidence; keep headroom and burst capacity flexible.

## Deep dive — derivations, edge cases and decision rules

Headroom is not a percentage chosen by habit; it follows from queueing delay at the utilisation you intend to run. For a single server with arrival rate $\lambda$, service rate $\mu$ and utilisation $\rho=\lambda/\mu$, the M/M/1 mean response time is service time multiplied by $1/(1-\rho)$. Real fleets are many-server systems, so the curve is softer, but the shape survives: delay is gentle to roughly 60–70% and then bends sharply. If the latency budget allows queueing to at most triple service time, then $1/(1-\rho)\le 3$ gives $\rho\le 2/3$, which is where the familiar two-thirds target comes from rather than from folklore. Capacity must simultaneously satisfy the failure case, so provisioned instances are the maximum of the latency case and the AZ-loss case, not their average:

$$N \ge \max\left(\frac{\lambda_{peak}}{\mu \rho_{max}},\ \frac{\lambda_{peak}}{\mu}\cdot\frac{A}{A-1}\right)$$

where $A$ is the number of AZs. With $A=3$ the failure term alone forces $\rho\le 0.67$ at peak; with $A=2$ it forces $\rho\le 0.5$, which is why two-AZ designs look expensive per request even when instances are cheap. Forecast error enters multiplicatively: if peak demand is lognormal with a 90th-percentile error of +30%, planning to the median forecast silently accepts a coin-flip on saturation, so the planning quantile should be set by the cost ratio of idle capacity to an outage hour.

**Second example (hypothetical).** A search tier peaks at 12,000 queries/s and each node serves 400 queries/s at the p99 target, so raw need is 30 nodes. Across three AZs with one lost, 45 nodes keep peak at 67% utilisation; at \$0.40/node-hour that is about \$13,100/month. Sensitivity: if a ranking change halves per-node throughput to 200 queries/s, need doubles to 90 nodes and the bill to roughly \$26,200 — capacity plans must therefore be re-derived after any change to per-request cost, not just after traffic growth. Conversely, if peak doubles but throughput also doubles through caching, node count is unchanged while network egress and cache memory become the binding resources, showing why each resource needs its own $\lambda/\mu$ line.

Edge cases beyond the usual list: correlated peaks, where a retry storm multiplies $\lambda$ precisely when $\mu$ falls because a dependency is slow; diurnal troughs so deep that minimum fleet size, not peak, sets cost; capacity that exists but is unusable because connection pools, file descriptors or ephemeral ports per node saturate first; and quota that is regional while demand shifts between regions. A subtler one is headroom erosion by gradual per-request bloat — each release adds 2% CPU, no single deploy alarms, and eighteen months later the AZ-loss margin is gone. Track rps-per-instance at SLO as a time series, not a one-off load-test artefact.

Decision rules: if p99 latency is the binding SLO and service time variance is high, then cap $\rho_{max}$ near 0.6 because queueing delay, not throughput, fails first. If the workload is batch with a deadline measured in hours, then run at 85–90% and buy headroom as queue slack instead, because delay is nearly free. If forecast error at the planning horizon exceeds 25%, then prefer autoscaling plus reservations on the base over fixed peak provisioning, because flexibility is worth more than unit discount. If losing one AZ must not degrade service, then provision to the $A/(A-1)$ term even when utilisation dashboards look wasteful, because that spare capacity is the failure budget. If per-request cost is trending up faster than traffic, then fund efficiency work before procurement, because buying nodes compounds the bloat.
 Finally, publish the headroom policy as numbers per tier — target utilisation, failure case, planning quantile — because an unwritten policy is renegotiated downward at every cost review, one quiet percentage point at a time, until the margin exists only in old planning documents.

### Sources
- [Google SRE Workbook — Managing Load](https://sre.google/workbook/managing-load/)
- [AWS Well-Architected Framework — Reliability Pillar](https://docs.aws.amazon.com/wellarchitected/latest/framework/reliability.html)

## Cheat sheet

- instances = peak_rps / rps_per_instance_at_SLO × (1 + headroom).
- 3-AZ survival at peak ⇒ run ≤67% utilisation normally.
- Plan to worst credible hour + lead time, never to average.
- Quotas and limits are capacity; inventory them before events.
- Optimise cost on the base, not on the headroom.

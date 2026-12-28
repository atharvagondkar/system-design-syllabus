---
title: Cost observability and FinOps for systems
group: 12 · Observability
order: 245
---
# Cost observability and FinOps for systems

## Definition
Cost observability is attributing cloud/infrastructure spend to services, teams, tenants, and features with enough granularity and timeliness to act on, and FinOps is the operating practice around it: showback/chargeback, budgets and alerts, unit economics (cost per request, per tenant, per transaction), and optimisation loops (rightsizing, commitment discounts, architecture changes). The engineering insight is that cost is a non-functional requirement like latency: systems emit cost signals, owners see them beside reliability signals, and design trade-offs price themselves in.

## Intuition
Cloud bills arrive as one large number weeks after the decisions that caused them; cost observability closes that feedback loop to days or hours and to the team that can change the code. The question shifts from 'why is the bill up 30%?' to 'cost per 1,000 orders rose 12% after the new search feature — is the conversion lift worth it?' That is a product decision with numbers, instead of a finance surprise.

## Diagram

```
[Cloud bill by tag/service] --> [Unit cost: $/1k requests, $/tenant]
        | anomaly alert              | rightsizing, tiering, commitments
        v                            v
[FinOps review] <------------- [Optimisation actions]
```

## How it works / Formal theory
**Attribution mechanics.** Tag/label every resource (service, team, environment, tenant tier) and enforce tagging policy at provisioning (admission checks, IaC linting); untagged spend is unowned spend. Shared costs (Kubernetes clusters, databases, network) need allocation models: namespace/pod resource requests vs usage for clusters (tools like Kubecost/OpenCost), query-level attribution for warehouses, egress by service. Cloud billing exports (AWS CUR, GCP billing export, Azure cost exports) into a warehouse enable per-service daily cost joined with traffic metrics for unit economics:

```
unit cost = service cost in period / business units in period
          e.g. $/1k requests, $/active tenant, $/GB processed
```

**Optimisation levers, roughly by size.** Architecture (cache, tier storage, avoid cross-AZ/region chatter — data transfer is the silent line item), rightsizing (instances/requests far above p95 usage), autoscaling and scheduling (non-prod off nights/weekends can halve its cost), storage tiering and retention, commitment discounts (Reserved Instances/Savings Plans/committed-use: 30–60% for steady baseline, bought only after rightsizing), spot/preemptible for fault-tolerant batch (60–90% discount), and deleting idle resources (unattached volumes, stale snapshots, forgotten load balancers). Observability itself is a cost centre: log/metric/trace volume discipline is FinOps.

**Guardrails.** Budgets with alerts at 50/80/100% forecast, anomaly detection on daily spend per service (a retry storm or leaked key mining crypto shows up as cost before it shows up as tickets), per-tenant cost for pricing and abuse detection, and cost review in design docs for features with material unit-cost impact. Chargeback (real budget transfer) changes behaviour more than showback (reporting), but needs trusted attribution first or it becomes an argument generator.

## Worked example
Hypothetical: a platform spends $480k/month. Attribution finds: 38% compute, 22% managed database, 15% observability ingestion, 12% data transfer, 13% storage/other. Actions: rightsizing over-provisioned services (p95 CPU 18% of requests) saves 25% of compute ≈ $45k; log tiering/sampling cuts observability by half ≈ $36k; keeping chatty services in-AZ and adding a cache tier cuts transfer 40% ≈ $23k; commitments on the now-stable baseline save a further 30% on $120k of steady compute ≈ $36k. Total modelled ≈ $140k/month (29%) without user-visible change. Unit view: cost per 1,000 API requests falls from $1.90 to $1.35, giving product a price for the next feature's budget. Figures illustrative; sequencing — attribute, rightsize, then commit — is the transferable lesson.

## Comparisons & trade-offs
| Lever | Typical saving | Risk/effort | Order |
|---|---|---|---|
| Delete idle/orphaned resources | 2–10% | Low | First |
| Rightsize compute/requests | 15–40% of compute | Low–medium; watch p95 | Early |
| Storage/log tiering & retention | 30–70% of that line | Low | Early |
| Autoscale + non-prod schedules | 20–50% non-prod | Medium | Early |
| Egress/architecture (cache, locality) | Varies, can be large | Medium–high | Design stage |
| Spot for batch/fault-tolerant | 60–90% on that compute | Medium; interruption handling | After resilience |
| Commitments (RI/Savings Plans) | 30–60% steady baseline | Lock-in if overbought | Last, post-rightsizing |

## Failure modes & traps
- **Buying commitments before rightsizing**, locking in discounts on waste.
- **Untagged resources** making attribution and ownership impossible; enforce tags at provisioning.
- **Optimising the visible line item** while egress, requests, or observability ingestion quietly dominate.
- **Average-utilisation rightsizing** that ignores p95/p99 peaks and causes latency incidents.
- **Chargeback on untrusted allocation**, teaching teams to game tags instead of saving money.
- **Cost alerts only at month-end invoice**; daily anomaly detection catches runaway loops and abuse early.
- **Treating cost cuts as pure finance** without SLO guardrails — cheaper and down is not cheaper.

## Interview follow-ups
**Q: Showback or chargeback?** A: Start with showback until attribution is trusted; move to chargeback for behaviour change once teams accept the numbers. Untrusted chargeback produces tag gaming and disputes, not savings.

**Q: What is unit cost and why does it beat total spend?** A: Cost per business unit (request, order, tenant) separates growth from inefficiency: total spend rising with 2x traffic at flat unit cost is healthy; unit cost rising at flat traffic is a regression to investigate.

**Q: How do you attribute shared Kubernetes cost?** A: Allocate node cost by namespace/pod resource requests (or usage) with tools like OpenCost/Kubecost, plus shared overhead spread proportionally; publish the model so teams trust it.

**Q: Biggest hidden cost in microservices?** A: Data transfer (cross-AZ/region, NAT gateways, egress) and observability volume. Both scale with chattiness and verbosity, invisible in per-service compute views.

**Q: When is spot capacity appropriate?** A: Fault-tolerant, checkpointable, or queue-driven batch work that survives interruption; not stateful primaries or latency-critical singletons without fallback.

## Deep dive — derivations, edge cases and decision rules

**Unit-cost decomposition and the commitment break-even.** Total spend movement mixes growth with efficiency, and the decomposition is multiplicative: if cost $C$ and business volume $V$ both change, unit cost $u = C/V$ obeys $\Delta \ln u \approx \Delta \ln C - \Delta \ln V$, so a 30% cost rise on 50% volume growth is a unit-cost *improvement* of about 13%, not a failure. Allocation has a similar hidden structure. In Kubernetes, a workload is typically charged on $\max(\text{request}, \text{usage})$ because the scheduler reserves the request; cluster cost then splits into workload cost plus idle cost, where idle is the gap between node capacity paid for and requests placed on it. Teams that inflate requests therefore export cost into the idle bucket unless allocation charges them for it. Commitments reduce to a break-even utilisation: if a committed unit costs a fraction $\alpha$ of on-demand price whether used or not, committing beats on-demand only when utilisation $u$ satisfies

$$u > \alpha$$

so a 40% discount ($\alpha = 0.6$) requires better than 60% average utilisation of the committed capacity across the whole term, including the troughs and the architecture change nobody has scheduled yet. Buying commitments against peak, or before rightsizing, fails this inequality by construction.

**Second example (hypothetical).** A data platform runs a cluster costing \$90,000/month, of which allocation shows 28% idle — about \$25,000/month of paid-for capacity no workload requested. Bin-packing improvements and request rightsizing recover half the idle, saving roughly \$12,500/month. Unit view: the platform processes 3 billion events/month, so cost is \$30 per million events before, \$25.80 after. Sensitivity: if event volume halves in a seasonal trough while cluster cost falls only 20% (fixed baseline, minimum node counts), unit cost jumps to about \$41 per million — an apparent efficiency collapse that is really fixed-cost deleverage, and the correct response is scheduling and baseline reduction, not blaming the pipeline team. If instead a commitment is bought covering 80% of current spend at $\alpha = 0.65$ and then volume halves, effective utilisation of committed capacity may fall below 65%, turning the discount into a premium over on-demand for the remainder of the term.

**Edge cases beyond the usual list.** Credits, refunds, and negotiated discounts applied at invoice level distort per-service unit costs unless allocated back proportionally. Multi-currency billing makes a service look more expensive purely through exchange-rate movement. Shared network costs — NAT gateways, cross-zone transfer — resist attribution and tend to be dumped into an overhead bucket nobody optimises. GPU and other fragmented resources strand capacity that allocation reports as idle but bin-packing cannot fix. Once commitments are sunk, their marginal cost is zero, which rationally encourages overuse until renewal, when the bill re-bases upward. Finally, cost anomaly detectors trained on daily spend false-alarm on legitimate launches and month-end batch cycles unless they know the business calendar.

**Decision rules.** If unit cost rises while volume is flat, then treat it as an engineering regression and assign an owner, because growth cannot explain it. If idle share exceeds roughly 20% of cluster cost, then fix requests and bin-packing before buying commitments, because discounting idle capacity locks in waste. If forecast utilisation of a commitment, including troughs, does not clear $\alpha$ with margin, then stay on-demand or commit a smaller baseline, because the break-even inequality is unforgiving. If attribution coverage falls below about 90% of spend, then stay with showback rather than chargeback, because billing teams from untrusted numbers teaches gaming, not saving.

### Sources
- [FinOps Foundation: FinOps Framework](https://www.finops.org/framework/)
- [OpenCost specification](https://opencost.io/docs/specification/)

## Cheat sheet
- Tag everything, enforce at provisioning; untagged = unowned. Billing export → warehouse → per-service daily cost.
- Unit economics: $/1k requests, $/tenant, $/order — growth vs inefficiency separated.
- Sequence: delete idle → rightsize → tier storage/logs → autoscale/spot → commitments last.
- Daily anomaly alerts and budgets; cost spikes are incident/abuse signals too.
- Watch egress/NAT and observability ingestion — the silent line items.

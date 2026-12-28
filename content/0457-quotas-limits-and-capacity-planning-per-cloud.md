---
title: Quotas, limits and capacity planning per cloud
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 457
---

## Definition

A cloud quota is a provider-enforced ceiling on how much of a resource an account, project, or subscription may consume in a scope, usually a region. Capacity planning is the discipline of forecasting demand, comparing it with those ceilings and with physical availability, and reserving or requesting headroom before growth or failure makes the ceiling binding. Quotas differ from rate limits: a quota might cap running vCPUs, elastic IPs, or load balancers, while a rate limit caps API calls or tokens per minute. Some quotas are adjustable by request, some are hard, and neither guarantees that the underlying hardware exists in a particular Availability Zone at a particular minute.

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           |  Quotas, limits and capacity planning  |
           |               per cloud                |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

Think of quotas as the width of doors you have already been granted, not the size of the building. Autoscaling can open more doors only if the account is allowed through them. A service that scales beautifully in a load test in one region can fail its first real launch because the production account has a default GPU quota of zero, a regional vCPU limit below the failover requirement, or an API throttle on the control plane used to create instances. Capacity work therefore starts weeks before peak: inventory, forecast, request, reserve, then test the actual launch path.

## How it works / Formal theory

Build a quota ledger keyed by cloud, account or project, region, service, resource, current usage, granted limit, forecast peak, and failover peak. AWS exposes Service Quotas and Trusted Advisor checks; GCP exposes quotas per project and region in Cloud Console and via monitoring metrics; Azure exposes subscription and regional vCPU quotas and resource-provider limits. Alert at thresholds such as 70% for planning and 85% for escalation, but set the threshold from lead time: if a quota increase can take days and demand doubles weekly, 70% is already late.

The core sizing equation separates steady demand, burst, and failure absorption:

```text
required_capacity = max(peak_demand, demand_after_losing_largest_failure_domain)
headroom_ratio    = granted_quota / required_capacity
request_trigger   = forecast_date_when_usage > 0.8 * granted_quota
```

For a three-AZ service that must survive one AZ loss at peak, each AZ normally carries one third of traffic but the surviving two must carry all of it, so provisioned capacity is at least 1.5x peak before safety margin. Reservations change the guarantee: AWS Capacity Reservations and Azure capacity reservation groups reserve instance capacity in a zone; GCP reservations and committed-use discounts are related but not identical, because a discount commitment alone does not reserve zonal hardware. Spot or preemptible capacity needs a separate plan because it can be reclaimed precisely when regional demand is high.

Also plan control-plane limits: instance launch rate, Kubernetes node provisioning, load-balancer target registration, DNS change rate, and model-API tokens per minute. Data-plane capacity without control-plane throughput still fails during a rapid scale-out or a region evacuation.

## Worked example

Hypothetical: a checkout API peaks at 12,000 requests per second. Load testing shows one node sustains 400 rps at the p95 latency target, so peak needs 30 nodes. Spread over three AZs, losing one AZ leaves two thirds of the fleet, so the fleet must be 45 nodes to keep 30 effective after failure. Add 20% growth headroom and the request becomes 54 nodes. If each node is 8 vCPUs, that is 432 vCPUs in the region, before batch jobs and the staging account's shared quota pool are counted. If the granted regional quota is 256 vCPUs, the design is not merely tight, it cannot execute its own failover story. The fix is a quota request to at least 512 vCPUs, a capacity reservation for the baseline 36 nodes, and a game day that terminates one AZ's nodes while watching launch throttling.

## Comparisons & trade-offs

| Approach | Guarantee | Cost profile | Best for |
|---|---|---|---|
| Default quotas + autoscaling | None beyond granted limits | Lowest, pay for use | Early products, spiky stateless tiers |
| Raised quotas only | Permission, not hardware | No direct cost | Removing artificial ceilings early |
| Capacity reservations | Zonal hardware held for you | Pay whether used or not | Baseline fleets, GPU scarcity, regulated launches |
| Committed-use discounts | Price, usually not placement | Discount for 1-3 year commitment | Stable baselines with flexible placement |
| Spot / preemptible | None; reclaimable | Deep discount | Batch, CI, fault-tolerant inference overflow |

Raising quotas is nearly free, so do it early and generously where policy allows. Reservations convert uncertainty into a fixed bill, so reserve the floor you are confident about and let on-demand or spot absorb the variable part.

## Failure modes & traps

- Quota granted in the wrong region or account: limits are scoped, and a new production account often starts lower than the sandbox where the prototype ran.
- GPU and specialised instance families have separate, often zero-default quotas; approval can require a business case and lead time.
- Failover maths forgotten: quota sized for peak in all AZs cannot absorb an AZ loss or a regional evacuation into a secondary region with default limits.
- Quota increase approved but no physical capacity: `InsufficientInstanceCapacity` style errors still occur for hot instance types in a zone.
- Shared quotas consumed by batch, CI, or a runaway autoscaler, starving the customer-facing tier; separate accounts or projects are a quota firewall.
- Treating tokens-per-minute for a managed model as infinite; inference launches throttle on request and token quotas before compute does.

## Interview follow-ups

**Q: How do you size quota for a multi-AZ service?** A: Start from measured per-node throughput at the latency target, compute nodes for peak, then divide by the fraction surviving the largest failure domain, add growth headroom, and convert to the quota unit, usually vCPUs per instance family per region.

**Q: Quota increase versus capacity reservation?** A: A quota is permission to consume up to a ceiling; a reservation holds actual zonal capacity. For scarce GPUs or a fixed launch date, permission without hardware is insufficient.

**Q: How early do you request increases?** A: Based on forecast crossing 80% of the limit minus provider lead time; for GPUs and large vCPU jumps, weeks ahead with a named event and expected duration.

**Q: What breaks first in a region evacuation?** A: Usually the destination region's quotas, image and snapshot availability, and control-plane launch rates, not the application code. Pre-raise quotas and rehearse the evacuation.

**Q: How do you stop one team eating everyone's quota?** A: Separate accounts/projects per environment, quota alarms per owner, and admission limits in the platform so batch work cannot consume the production floor.

## Deep dive — derivations, edge cases and decision rules

### Lead time converts a percentage into a deadline

A quota alert threshold is really a statement about growth rate and provider lead time. If usage grows exponentially at rate $r$ per week and an increase takes $L$ weeks to approve, the request must fire when usage $U$ satisfies $U e^{rL} \le Q$, i.e. at fraction

$$\frac{U}{Q} \le e^{-rL}$$

of the granted quota $Q$. At $r = 10\%$ weekly growth and $L = 3$ weeks, that fraction is $e^{-0.3} \approx 0.74$; at $25\%$ weekly growth it falls to $0.47$, so a fixed "alert at $80\%$" rule is already too late for fast growers. Control-plane throughput has a parallel derivation: scaling from $n_0$ to $n_1$ nodes at launch rate $\lambda$ nodes per minute takes $(n_1-n_0)/\lambda$ minutes regardless of quota headroom, and if that exceeds the time for queues to saturate, the binding constraint is launch rate, not vCPUs. Token quotas for managed models behave identically with tokens per minute replacing nodes: sustainable request rate is $\text{TPM}/\bar{t}$ where $\bar{t}$ is mean tokens per request, so prompt-length growth silently lowers request capacity at fixed quota.

### Second example: a GPU inference launch, sensitivity on growth

Hypothetical: a document-understanding product needs $48$ GPUs at launch peak, each request consuming about $2{,}800$ tokens against a managed-model fallback quota of $1.2$ million tokens per minute. The fallback alone sustains $1.2\text{M}/2{,}800 \approx 429$ requests per minute, roughly $7$ per second — two orders below the $600$ rps launch forecast, so the GPU fleet is the product and the API is a rounding error. Current GPU quota is zero in the launch region; approval historically takes $4$ weeks, and demand is forecast to grow $18\%$ weekly after launch. Request sizing: peak $48$ GPUs, plus one AZ of headroom at $1.5\times$ gives $72$, plus growth over the approval-plus-quarter horizon, so request $128$ to avoid re-filing mid-quarter. Sensitivity: if growth is only $6\%$ weekly, $96$ GPUs suffice for the quarter and the larger request wastes negotiating capital; if prompt length doubles to $5{,}600$ tokens, fallback capacity halves to about $214$ requests per minute and overflow design must shed batch traffic earlier. Reserving $32$ GPUs as the floor while leaving $16$ to on-demand balances the fixed bill against launch uncertainty.

### Quota failure modes in the wild

Quotas granted per instance family strand capacity when the autoscaler picks a different family. Regional quota looks ample while the specific AZ with capacity has none of the requested type. Sandbox accounts accumulate generous limits that production accounts, created later, do not inherit. Load tests in a shared account consume quota and throttle production neighbours. Quota increases approved for a named event expire or are reclaimed after it. Model token quotas count input plus output on some providers and only one side on others, so identical workloads throttle at different rates per cloud. Quota ledgers also rot: owners change teams, events pass, and limits granted for a launch remain as unmonitored headroom that a runaway autoscaler can spend. Review the ledger quarterly against actual peaks, not against the forecasts that justified it.

### Decision rules

- If $e^{-rL}$ for your growth and lead time is below $0.8$, then set quota alerts at that fraction, not at a generic $80\%$.
- If launch-rate maths gives scale-out time above half the RTO or queue-saturation time, then pre-warm capacity instead of relying on autoscaling.
- If a launch date is fixed and the resource is GPU-class, then request quota at least $2L$ weeks ahead and reserve the floor.
- If fallback token quota sustains under $10\%$ of forecast peak, then design explicit load shedding; do not call it a fallback.
- If batch and customer-facing tiers share an account, then split accounts before the next peak event.

### Sources

- [AWS Service Quotas user guide](https://docs.aws.amazon.com/servicequotas/latest/userguide/intro.html)
- [Google Cloud quotas view and manage documentation](https://cloud.google.com/docs/quotas/view-manage)

## Cheat sheet

- Quota = permission ceiling; reservation = held hardware; commitment = price.
- Three-AZ, survive one loss: provision at least 1.5x peak before margin.
- Alert at 70% to plan, 85% to escalate; earlier if lead time is long.
- Ledger fields: scope, region, resource, usage, limit, peak, failover peak, owner.
- GPU, token-per-minute, and control-plane limits are the usual launch-day surprises.
- Separate accounts/projects are the simplest quota blast-radius control.

## Primary sources


- AWS Documentation, Well-Architected Framework pillars (six pillars): https://docs.aws.amazon.com/wellarchitected/latest/framework/workloads.html
- AWS Documentation, What Is AWS Control Tower? (landing zone, controls, Account Factory): https://docs.aws.amazon.com/controltower/latest/userguide/what-is-control-tower.html
- Google Cloud Documentation, Landing zone design in Google Cloud: https://cloud.google.com/architecture/landing-zones

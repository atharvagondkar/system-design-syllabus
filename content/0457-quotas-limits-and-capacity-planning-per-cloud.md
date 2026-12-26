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

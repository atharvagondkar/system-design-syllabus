---
title: FinOps and cost architecture per cloud
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 456
---
# FinOps and cost architecture per cloud

> 18.5 Reliability, DR, compliance & FinOps · Priority P0

## Definition

FinOps and cost architecture make cloud spend a designed, owned quantity: tagging and allocation, commitment management, rightsizing, architecture choices that shape unit cost, and the cultural loop (inform → optimise → operate) that keeps engineering decisions connected to their bills across AWS, GCP and Azure.

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           | FinOps and cost architecture per cloud |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

Cloud converts capital expenditure into metered operating cost, which means architecture decisions are pricing decisions made daily by engineers. FinOps exists to give those engineers timely unit-cost feedback — cost per request, per tenant, per training run — rather than a monthly invoice nobody can act on.

## How it works

Foundations:
- **Allocation**: accounts/projects/subscriptions per team or product, mandatory tags/labels (owner, cost centre, environment) enforced by policy, shared-cost splitting rules documented; untagged spend reported as a defect. Billing exports to warehouse (AWS CUR, GCP billing export to BigQuery, Azure Cost Management exports) for analysis beyond console dashboards.
- **Commitments**: Savings Plans / committed-use discounts / reservations covering the stable floor (target high coverage of baseline, measured by coverage and utilisation percentages), reviewed quarterly as workloads shift; GPU and database commitments scrutinised for generation lock-in.
- **Rightsizing and waste**: idle resources, oversized instances, unattached volumes/snapshots, old load balancers, non-prod running 24×7 (schedules to off-hours), storage lifecycle tiers, log retention — automated recommendations (Compute Optimizer, GCP recommender, Azure Advisor) with owner tickets and expiry.
- **Architecture unit economics**: serverless vs provisioned crossover, egress/data-transfer design, caching hit ratios, warehouse scan discipline, AI token cost per task — reviewed in design docs with estimated cost at expected scale.

Operating rhythm: daily anomaly alerts (spend deviation by service/account), weekly team showback, monthly business review with unit-cost trends, budgets with forecast alerts at 50/80/100%. Chargeback (real budget impact) changes behaviour more than showback, but needs trusted allocation first.

```
unit_cost = total_service_cost / business_units (requests, orders, active users, tokens)
commitment_coverage = committed_usage / total_eligible_usage; utilisation = used / committed (both should be high)
waste_ratio = idle + oversized + orphaned spend / total spend
```

Per-cloud tooling: AWS Cost Explorer, Budgets, Cost Anomaly Detection, Compute Optimizer; GCP Billing reports, budgets/alerts, Recommender, committed-use analysis; Azure Cost Management + Billing, Advisor, reservation utilisation. Third-party platforms aggregate multi-cloud and Kubernetes cost allocation (OpenCost/Kubecost) where native tooling stops.

Sustainability and cost increasingly share tooling: carbon reports per cloud (AWS Customer Carbon Footprint, GCP Carbon Footprint, Azure emissions dashboard) join the same allocation tags, so region choice, instance efficiency and idle waste show both dollar and carbon impact. Procurement leverage completes the picture — enterprise agreements negotiated with usage data in hand, marketplace purchases counting toward commitments, and support tiers matched to actual escalation needs. Mature FinOps is unglamorous: trusted allocation, steady commitment management, unit-cost visibility in product decisions, and engineers who can predict the bill impact of their design before it ships.

## Worked example

Hypothetical: $1.2M/month cloud bill growing 8% monthly against 3% revenue growth. Programme: tagging enforcement cuts untagged spend from 22% to 3%; commitment coverage on compute rises 40% → 75% of baseline (saving ~$90k/month); non-prod schedules and idle cleanup save $45k; warehouse scan caps and materialised views cut analytics $30k; egress redesign (regional caching, endpoint use) saves $25k. Unit cost per order becomes the headline metric in product reviews, so a feature doubling inference cost per order is a visible trade-off, not a surprise. Anomaly alert catches a misconfigured retry loop burning $8k/day within 6 hours instead of at month-end.

## Comparisons & trade-offs

| Dimension | AWS | GCP | Azure |
|---|---|---|---|
| Billing data | CUR to S3/Athena | Export to BigQuery | Cost Management exports |
| Commitments | Savings Plans, RIs | CUDs (spend/resource) | Reservations, Savings Plans |
| Recommendations | Compute Optimizer | Recommender | Azure Advisor |
| Anomaly/budgets | Cost Anomaly Detection, Budgets | Budgets, anomaly alerts | Budgets, cost alerts |
| K8s cost | Kubecost/OpenCost, CUR split | GKE cost allocation | AKS cost analysis |

## Failure modes & traps

Optimising instance prices while egress/AI tokens dominate; commitments bought for peak instead of floor; showback nobody reads and no owner per cost line; tagging optional so allocation is fiction; engineering incentives rewarding shipping speed with no unit-cost visibility; deleting resources for savings without checking backup/DR roles; FinOps as finance-only reporting instead of engineering practice.

## Interview follow-ups

**Q: First 90 days of FinOps?** A: Allocation/tagging, anomaly alerts, commitment coverage on the floor, top-10 waste items, unit-cost metric for the flagship product.

**Q: Commitment strategy under uncertainty?** A: Commit to the p10–p25 floor with flexible instruments (compute Savings Plans, spend CUDs), shorter terms where architecture is changing, quarterly true-ups.

**Q: Kubernetes cost allocation?** A: Namespace/team labels, requests-based allocation via OpenCost/Kubecost, idle capacity assigned to platform, showback per service.

**Q: AI cost governance?** A: Token budgets per feature/tenant, model routing by task difficulty, caching, cost-per-successful-task as the metric, alerts on retry loops.

**Q: Chargeback vs showback?** A: Showback until allocation is trusted, then chargeback for controllable spend; shared platform costs allocated by transparent drivers.

## Cheat sheet

- Allocate everything: accounts + enforced tags; untagged spend is a defect.
- Commit the floor, measure coverage and utilisation, review quarterly.
- Unit cost per business outcome beats total bill as the headline.
- Daily anomaly alerts; weekly showback; monthly unit-cost review.
- Architecture choices (egress, scans, tokens, caching) are pricing decisions.

## Primary sources


- AWS Documentation, Well-Architected Framework pillars (six pillars): https://docs.aws.amazon.com/wellarchitected/latest/framework/workloads.html
- AWS Documentation, What Is AWS Control Tower? (landing zone, controls, Account Factory): https://docs.aws.amazon.com/controltower/latest/userguide/what-is-control-tower.html
- Google Cloud Documentation, Landing zone design in Google Cloud: https://cloud.google.com/architecture/landing-zones

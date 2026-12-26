---
title: Choosing a cloud: workload, data gravity, team, commercial factors
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 430
---
# Choosing a cloud: workload, data gravity, team, commercial factors

> 18.1 Service mapping & compute across clouds · Priority P1

## Definition

Choosing a cloud is a multi-factor decision — workload fit, data gravity, team skills, commercial terms, regulatory constraints and exit cost — made per workload or per estate, not a brand preference. The output should be a scored decision with named deal-breakers, not a feature checklist tally.

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           |     workload, data gravity, team,      |
           |           commercial factors           |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

Clouds are more alike than their marketing and more different than their service tables. The deciding factors are usually boring: where the data already lives, which identity system the company runs, what discounts are already committed, and which specific service (a database, an AI model, a GPU fleet) the architecture truly depends on.

## How it works

Structure the decision in four passes:

1. **Deal-breakers first**: data residency/sovereignty regions, compliance certifications (HIPAA BAA, PCI, FedRAMP, local regulator approvals), required models/GPUs, latency to users/plants, existing enterprise agreements (Microsoft EA pushes Azure; Google Workspace pushes GCP; neither is decisive alone).
2. **Workload fit**: score the 3–5 services the design actually hinges on — e.g. global strongly consistent SQL (Spanner), DynamoDB-style key-value at scale, Cosmos multi-region writes, BigQuery analytics, Bedrock model choice, Azure OpenAI in Microsoft Foundry model access, GPU capacity in needed regions. Generic compute/storage/networking rarely decide.
3. **Economics over 3 years**: list price is fiction; model committed-use discounts, egress patterns, support tiers, and the cost of the team. Include migration and dual-running costs, plus the option value of exit (portability layers cost money too).
4. **Team and operability**: existing skills, hiring market, IaC/tooling familiarity, support quality and escalation paths, partner ecosystem in your geography.

Data gravity quantifies pass 2: moving or repeatedly querying large datasets across clouds incurs egress fees and latency that can dwarf compute differences.

```
egress_cost ≈ GB_transferred_per_month × $0.05–0.09/GB (typical internet egress, varies)
gravity_check: if analytics scans 500 TB/month beside the data, co-locate compute or pay ~$25k+/month to move results/raw data
```

Multi-cloud is a deliberate purchase of leverage/resilience at the price of duplicated platform work; single-cloud with portable seams (Kubernetes, Terraform, OpenTelemetry, S3-compatible storage) is the usual sweet spot.

A useful scoring rubric weights factors explicitly — for example workload fit 30%, economics 25%, team/operability 20%, compliance/residency 15%, exit cost 10% — with deal-breakers applied before scoring so a high total cannot launder a fatal flaw. Score with evidence: run the hinge workload as a spike on the top two clouds for two weeks, measure the actual service behaviour and bill, and interview the support/account teams you would escalate to. Revisit the weights when strategy changes (new geography, acquisition, AI-first pivot); the rubric is a decision record, not a permanent verdict, and documenting dissent prevents relitigating the choice every quarter.

## Worked example

Hypothetical: a fintech with 800 TB in an on-prem warehouse, Microsoft 365 estate, needing AI document processing in EU regions and low-latency APIs in Singapore. Deal-breakers: EU residency, PCI scope. Scoring: Azure gains from Entra ID integration and EA discounts; GCP gains from BigQuery + Gemini document AI; AWS gains from Singapore region depth and Bedrock model choice. Economics: warehouse migration dominates — whichever cloud hosts the warehouse pulls analytics compute with it (gravity). Decision: primary cloud for data + AI, documented exit seams, revisit at EA renewal. The numbers that decided it were egress and discount commitments, not instance prices.

## Comparisons & trade-offs

| Factor | AWS | GCP | Azure |
|---|---|---|---|
| Typical gravity | Broadest service depth | Data/AI (BigQuery, Gemini) | Microsoft estate, hybrid (Arc) |
| Commercial lever | EDP commitments, Savings Plans | CUDs, committed spend | EA/MACC commitments |
| Hybrid story | Outposts | Google Distributed Cloud (GDC; Anthos successor line) | Azure Arc, Stack |
| Watch-out | Service sprawl, IAM complexity | Smaller partner/region footprint in places | SKU/region variability, licensing complexity |

## Failure modes & traps

Choosing on a single benchmark or a salesperson's discount that expires; ignoring egress until the first cross-cloud analytics bill; committing 3-year spend before the workload shape is known; letting one team's preference fragment the estate into three half-built platforms; assuming "multi-cloud" equals resilience without tested failover; forgetting support, training and hiring in total cost.

## Interview follow-ups

**Q: When is multi-cloud worth it?** A: Regulatory mandate, genuine best-of-breed dependency (e.g. one AI model + one data platform), M&A inheritance, or negotiating leverage at very large spend — with a platform team funded for duplication.

**Q: How do you avoid lock-in without paying for full portability?** A: Portable seams at commodity layers (containers, IaC, OTel, SQL), native services where they earn it, and an exit-cost estimate reviewed yearly.

**Q: The CFO wants the cheapest. Response?** A: Three-year TCO with discounts, egress, migration, team and risk; cheapest list price rarely survives contact with data gravity.

**Q: Startup vs enterprise choice?** A: Startups optimise speed/credits/hiring; enterprises optimise governance, agreements and integration with existing identity/estate.

**Q: Revisit cadence?** A: At commitment renewals and when a deal-breaker changes (new region, model, regulation) — not continuously.

## Cheat sheet

- Deal-breakers → hinge services → 3-year economics → team/operability.
- Data gravity and egress usually outrank instance pricing.
- Commitments (EDP/CUD/MACC) are part of the architecture decision.
- Single cloud + portable seams beats accidental multi-cloud.
- Write the decision down with scores and exit cost; revisit at renewals.

## Primary sources


- AWS Documentation, Choosing an AWS compute service (EC2, Lambda, ECS/EKS, Fargate, Batch): https://docs.aws.amazon.com/decision-guides/latest/decision-guides/choosing-aws-compute-service.html?tag=sekin0c-20
- AWS Documentation, Create an Amazon EKS Auto Mode cluster: https://docs.aws.amazon.com/eks/latest/userguide/create-cluster-auto.html
- Google Cloud Documentation, Select a managed container runtime environment (Cloud Run incl. functions, GKE Autopilot): https://cloud.google.com/architecture/select-managed-container-runtime-environment
- Microsoft Learn, Comparing AKS with other Azure container options (AKS Automatic, Container Apps, Functions): https://learn.microsoft.com/en-us/azure/aks/compare-container-options-with-aks

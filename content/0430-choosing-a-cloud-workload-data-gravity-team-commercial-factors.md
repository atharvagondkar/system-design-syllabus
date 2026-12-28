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

## Deep dive — derivations, edge cases and decision rules

Consider a hospital imaging group as the second decision case, unlike the fintech above. It holds $2.4$ PB of studies, adds $60$ TB monthly, and wants AI triage models plus researcher analytics. Inference needs only the newest studies, roughly $2$ TB hot, while research queries scan cold archives. The naive comparison prices GPU instances across clouds; the binding constraints are archive egress, medical-device certification of the viewing stack, and whether de-identification pipelines satisfy the relevant health-data rules in each region.

Data gravity can be priced as an annual tax on separation:

$$C_{\text{gravity}}=V_{\text{moved}}\cdot r_{\text{egress}}+Q\cdot C_{\text{remote scan}}+C_{\text{dual-run}}$$

If researchers move $150$ TB/month out of the archive cloud for analysis elsewhere at an illustrative USD 0.05/GB, egress alone is about USD 7,500/month, or USD 90,000/year. Sensitivity is linear and unforgiving: doubling research activity doubles the tax, while co-locating analytics beside the archive converts it into internal scan costs that are usually far lower. Conversely, moving the $2.4$ PB archive itself at $5$ Gbps effective throughput takes $2.4\times10^{15}\times8/5\times10^9\approx3.84\times10^6$ seconds, about $44$ days of perfect transfer, and egress fees at the same illustrative rate approach USD 120,000. Archive location is therefore a multi-year commitment, whatever the contract says.

Commitment risk deserves expected-value treatment. Suppose a three-year committed-spend agreement saves $25\%$ on a forecast USD 4 million annual bill, but there is a $30\%$ chance a merger or service closure cuts usage by half in year two. Expected shortfall waste can erase the discount: in the bad branch, paying for unused commitment at roughly USD 1 million/year for two years, weighted by $0.3$, is USD 600,000 of expected waste against headline savings of USD 3 million over three years. The agreement may still win, but only after this arithmetic, and with ramp clauses, service-scope flexibility and true-down rights negotiated while leverage exists.

Team factors are similarly quantifiable. If the group employs four platform engineers fluent in one cloud and none in another, hiring or retraining delay of six months on a programme worth USD 200,000/month in clinical throughput dwarfs a $10\%$ instance price gap. Support quality shows up during the first severity-one incident, not in a spreadsheet; reference calls with similar regulated customers are evidence, while roadmap promises are not.

Rules: if annual egress tax exceeds $15\%$ of the compute saving from another cloud, then co-locate compute with the archive. If archive transfer time exceeds the migration window, then treat the incumbent location as fixed and optimise around it. If commitment savings depend on usage forecasts beyond $18$ months, then demand ramp and flexibility clauses or shorten the term. If a required model, GPU type or certification is unavailable in the required region, then eliminate that cloud regardless of score. If team fluency differs by more than one senior engineer equivalent, then price hiring delay into total cost explicitly.

Exit cost should be rehearsed, not merely estimated. Exporting a representative dataset, restoring it into a second cloud's managed database, and timing the exercise converts lock-in anxiety into a measured number: if restore takes $9$ hours and egress costs USD 4,000 for the sample scaled to production, the board can judge whether portability layers are worth their ongoing complexity. Repeat the drill annually, because data volume growth silently lengthens exit time. A cloud choice with a tested, affordable exit is strategically different from one whose exit is theoretical, even if daily operations look identical.

Negotiating leverage peaks before signature and decays afterwards, so contract terms are architecture. Price-protection clauses, egress fee caps, termination assistance and data-return formats negotiated now are worth more than equivalent discounts, because they preserve options when strategy changes. Involve procurement and legal while the technical evaluation still has two credible finalists; once a winner is announced internally, leverage evaporates. Document which terms were secured and which were refused, since refused terms are evidence about how the relationship will behave under stress.

### Sources
- [AWS Cloud Adoption Framework](https://docs.aws.amazon.com/whitepapers/latest/overview-aws-cloud-adoption-framework/welcome.html)
- [Microsoft Cloud Adoption Framework](https://learn.microsoft.com/en-us/azure/cloud-adoption-framework/overview)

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

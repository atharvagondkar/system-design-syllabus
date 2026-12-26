---
title: Cloud service-mapping fluency: AWS ↔ GCP ↔ Azure equivalents table
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 423
---
# Cloud service-mapping fluency: AWS ↔ GCP ↔ Azure equivalents table

> 18.1 Service mapping & compute across clouds · Priority P0

## Definition

Cloud service-mapping fluency is the ability to translate an architecture between AWS, GCP and Azure service-by-service while naming where the apparent equivalents differ in semantics, limits or pricing model enough to change the design. It is a translation skill with a false-friends list, not a memorised catalogue.

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           |   AWS <-> GCP <-> Azure equivalents    |
           |                 table                  |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

Think of three dialects for the same grammar: compute, storage, data, messaging, networking, identity, observability. Most sentences translate word-for-word; the exam — and the migration — is decided by the words that do not: DynamoDB is not Cosmos DB is not Firestore, Spanner has no true AWS/Azure twin, and Azure's subscription/resource-group model reshapes governance compared with AWS accounts or GCP projects.

## How it works

Build the table by category, then annotate each row with the design-relevant delta.

| Category | AWS | GCP | Azure |
|---|---|---|---|
| Object storage | S3 | Cloud Storage | Blob Storage / ADLS Gen2 |
| Managed K8s | EKS | GKE | AKS |
| Serverless containers | ECS/Fargate, App Runner | Cloud Run | Container Apps |
| Functions | Lambda | Cloud Run functions | Azure Functions |
| Relational | RDS, Aurora | Cloud SQL, AlloyDB | Azure SQL, Flexible Server |
| Global SQL | Aurora Global (async) | Spanner | Cosmos DB (SQL API), Azure SQL Hyperscale |
| Key-value/NoSQL | DynamoDB | Firestore, Bigtable | Cosmos DB |
| Warehouse | Redshift, Athena | BigQuery | Synapse, Fabric |
| Queue/pub-sub | SQS, SNS, EventBridge | Pub/Sub | Service Bus, Event Grid |
| Streaming | Kinesis, MSK | Pub/Sub + Dataflow | Event Hubs |
| API gateway | API Gateway | Apigee / API Gateway | API Management |
| Identity | IAM + Identity Center | Cloud IAM | Entra ID + Azure RBAC |
| Secrets/KMS | Secrets Manager, KMS | Secret Manager, KMS | Key Vault |
| DNS/traffic | Route 53 | Cloud DNS | Azure DNS, Traffic Manager, Front Door |
| AI platform | Bedrock + AgentCore | Gemini Enterprise Agent Platform (formerly Vertex AI) | Microsoft Foundry |

Then the deltas that matter. Networking: AWS VPCs are regional with AZ subnets; GCP VPCs are global with regional subnets — one GCP VPC spans regions, changing hub-and-spoke designs. Azure VNets are regional, and Private Endpoints/Private Link shape private access differently from AWS PrivateLink or GCP Private Service Connect. Identity: AWS policies attach to principals and resources with explicit deny; GCP IAM is allow-only with deny policies layered later; Azure splits Entra ID (who) from Azure RBAC (what on resources) with management groups above subscriptions. Billing/governance units differ: AWS account ≈ GCP project ≈ Azure subscription, but Azure adds resource groups as a lifecycle container with no direct twin.

Pricing models are semantic too: BigQuery on-demand charges per bytes scanned, Athena similarly, Redshift provisioned charges for cluster time; DynamoDB on-demand vs Cosmos RU/s provisioning changes capacity planning; Lambda bills per ms, Cloud Run per request-time with concurrency up to 80+ per instance, Azure Functions consumption vs Premium changes cold-start behaviour.

## Worked example

Hypothetical: an AWS design uses DynamoDB (on-demand), SQS, Lambda, API Gateway and S3, at 5k writes/s with single-digit-ms reads. Translating to Azure: Cosmos DB with provisioned RU/s (you must now forecast throughput and partition-key hot spots price differently), Service Bus (sessions, duplicate detection — richer than SQS), Azure Functions Premium (to avoid consumption cold starts at this rate), APIM, Blob. The architecture survives, but capacity management moves from "on-demand absorbs it" to explicit RU budgeting — a design change, not a rename. To GCP: Firestore or Bigtable (hot-row behaviour differs), Pub/Sub (no FIFO queue equivalent in the SQS sense; ordering keys approximate it), Cloud Run functions, Apigee.

## Comparisons & trade-offs

| Dimension | AWS | GCP | Azure |
|---|---|---|---|
| Breadth of services | Deepest catalogue | Fewer, more opinionated | Deep, enterprise/Windows gravity |
| Global data services | Aurora Global, DynamoDB global tables | Spanner, Firestore multi-region | Cosmos DB multi-region writes |
| Networking model | Regional VPC | Global VPC | Regional VNet + Front Door |
| Governance unit | Account / Organizations | Project / folders | Subscription / management groups |
| AI services | Bedrock model choice | Gemini + Agent Platform tooling | Foundry Models + Foundry Agent Service |

## Failure modes & traps

Assuming SQS FIFO ≈ Pub/Sub ordering ≈ Service Bus sessions; assuming IAM policies port literally (deny semantics and condition keys differ); forgetting egress and cross-AZ data charges differ per cloud; mapping Aurora to Cloud SQL and losing storage-compute separation; treating Azure resource groups as folders (deleting one deletes resources); quoting service names without limits (Lambda 15-min cap, Cloud Run request timeouts, APIM tiers).

## Interview follow-ups

**Q: You designed on AWS; redo it on GCP. First three changes?** A: Global VPC simplifies multi-region networking; Spanner/BigQuery may replace Aurora+Redshift with different consistency/cost models; IAM becomes allow-only with org policies as guardrails.

**Q: Which service has no equivalent anywhere?** A: Spanner's externally consistent global SQL; closest are Cosmos DB (tunable consistency, not strict serialisable globally by default) and Aurora Global (single-writer).

**Q: How do you keep mapping knowledge current?** A: Anchor on categories and deltas, verify limits/pricing at design time; names churn yearly, semantics churn slowly.

**Q: When does mapping fluency mislead?** A: When it forces a lift-and-shift shape onto a cloud whose native primitive (BigQuery, Cosmos, DynamoDB streams) would simplify the design.

**Q: Estimate migration effort from the table?** A: Stateless tiers translate in days; data services with different consistency/partitioning dominate — budget by stateful rows, not service count.

## Cheat sheet

- Account ≈ project ≈ subscription; resource groups are Azure-only lifecycle units.
- GCP VPC global; AWS/Azure regional. PrivateLink ≈ Private Service Connect ≈ Private Link.
- Spanner: no twin. DynamoDB on-demand vs Cosmos RU/s vs Firestore/Bigtable hot-row rules.
- BigQuery/Athena: pay per scan. Lambda 15 min max; Cloud Run high concurrency per instance.
- Always state the delta, not just the equivalent name.

## Primary sources


- AWS Documentation, Choosing an AWS compute service (EC2, Lambda, ECS/EKS, Fargate, Batch): https://docs.aws.amazon.com/decision-guides/latest/decision-guides/choosing-aws-compute-service.html?tag=sekin0c-20
- AWS Documentation, Create an Amazon EKS Auto Mode cluster: https://docs.aws.amazon.com/eks/latest/userguide/create-cluster-auto.html
- Google Cloud Documentation, Select a managed container runtime environment (Cloud Run incl. functions, GKE Autopilot): https://cloud.google.com/architecture/select-managed-container-runtime-environment
- Microsoft Learn, Comparing AKS with other Azure container options (AKS Automatic, Container Apps, Functions): https://learn.microsoft.com/en-us/azure/aks/compare-container-options-with-aks

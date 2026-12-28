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

## Deep dive — derivations, edge cases and decision rules

A sharper translation exercise is an order-event platform moving from AWS to GCP, distinct from the DynamoDB example above. Assume $12{,}000$ events/s, each $1.5$ KB, retained for seven days, with per-order ordering and replay for fraud models. Ingest volume is $18$ MB/s, or about $1.56$ TB/day before replication and indexing. On AWS this might be Kinesis shards plus S3 and Athena; on GCP, Pub/Sub plus BigQuery; on Azure, Event Hubs plus Fabric or Synapse. The names align neatly in a table, yet ordering, replay and scan pricing pull the design apart.

Capacity translation starts from the unit each service meters:

$$U=\left\lceil\frac{\lambda}{\lambda_{\text{unit}}}\right\rceil,\qquad C_{\text{scan}}=Q\cdot D_{\text{scanned}}\cdot r_{\text{scan}}$$

If a hypothetical shard or throughput unit absorbs $1{,}000$ events/s, ingest needs at least $12$ units, and $18$ after $50\%$ burst headroom. Ordering is the semantic trap: partition-key ordering preserves sequence per order, while a global FIFO assumption would serialise unrelated orders and collapse throughput. Sensitivity runs through analytics rather than ingest. Suppose fraud queries scan $40$ TB/day after partition pruning; at an illustrative USD 5 per TB scanned, that is USD 200/day. If analysts forget date filters and scan historical tables totalling $300$ TB, one careless query costs about USD 1,500. Provisioned warehouse capacity would smooth that spike into a fixed hourly bill, which may be preferable for finance even when average cost is higher.

Identity translation has similar hidden multipliers. A policy granting read access to one bucket prefix does not map cleanly onto dataset-level grants, column-level security and row filters; the translated design may need separate datasets per tenant class. Networking differs too: a single global VPC can make multi-region ingest look free of routing work, while regional VPCs force explicit transit design, yet data-residency rules may still forbid the global topology that the network permits. Encryption keys, audit log retention and support escalation paths are also part of equivalence, because a regulator asks about those, not about service names.

Edge cases appear during cutover rather than steady state. Dual-writing events to both clouds doubles egress if producers sit in the old cloud: $1.56$ TB/day at an illustrative USD 0.05/GB is roughly USD 78/day, small beside engineering time, but replaying a $90$-day backfill of $140$ TB costs about USD 7,000 and, at $2$ Gbps effective throughput, takes $6.5$ days. Clock skew and duplicate delivery during dual-write can corrupt per-order sequences unless event IDs and sequence numbers are carried end to end. A mapping table that omits these migration mechanics understates the project.

Decision rules: if ordering is required only per key, then choose partition-key streaming and reject global FIFO designs. If scan volume varies by more than $5\times$ between quiet and peak days, then compare on-demand scanning against provisioned capacity using p95 query days, not averages. If a service has no counterpart for a relied-upon feature such as sessions or transactions, then redesign that component explicitly instead of emulating it with glue. If dual-write egress plus backfill time exceeds the cutover window, then move producers first or stage data through regional storage. If residency forbids global replication, then treat global-network convenience as irrelevant.

A translation scorecard should record, for every mapped row, the metering unit, the consistency model, the failure semantics and the quota that binds first. Those four fields predict migration pain better than feature lists. In this event platform, metering moved from shard-hours and scanned bytes to message operations and scanned bytes, consistency moved from per-shard sequence to per-key ordering with at-least-once delivery, and the first binding quota was subscriber throughput during replay rather than ingest. Replaying seven days of events, about $10.9$ TB, into a rebuilt fraud model must not throttle live subscribers; separate replay subscriptions with their own quotas are a design requirement that no service-name table reveals.

### Sources
- [Google Cloud service comparison](https://cloud.google.com/free/docs/aws-azure-gcp-service-comparison)
- [Azure for AWS professionals](https://learn.microsoft.com/en-us/azure/architecture/aws-professional/services)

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

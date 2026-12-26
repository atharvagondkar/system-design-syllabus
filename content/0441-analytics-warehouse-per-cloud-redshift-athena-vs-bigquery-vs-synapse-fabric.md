---
title: Analytics/warehouse per cloud: Redshift/Athena vs BigQuery vs Synapse/Fabric
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 441
---
# Analytics/warehouse per cloud: Redshift/Athena vs BigQuery vs Synapse/Fabric

> 18.3 Data, messaging & edge per cloud · Priority P1

## Definition

Analytics warehouses — Redshift/Athena (AWS), BigQuery (GCP), Synapse/Fabric (Azure) — run large-scale SQL over columnar data for BI, reporting and data science. The architectural split is provisioned clusters (Redshift, Synapse dedicated pools) versus serverless per-query billing (Athena, BigQuery on-demand, Fabric capacity), with storage increasingly separated from compute.

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           |     Redshift/Athena vs BigQuery vs     |
           |             Synapse/Fabric             |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

Warehouses trade transactional flexibility for scan speed: columnar storage, vectorised execution and massively parallel processing turn terabyte scans into seconds. The design questions are data modelling (star schema vs wide tables), workload management (who gets concurrency), and cost governance (who may scan what).

## How it works

- **BigQuery**: fully serverless, storage/compute separated, on-demand pricing per bytes scanned (with slots/editions for predictable capacity), partitioning + clustering for pruning, materialised views, BI Engine cache, ML in SQL. Dremel execution tree shuffles intermediate results in memory. Slot reservations cap concurrency/cost for large estates.
- **Redshift**: provisioned clusters (RA3 with managed storage) or Redshift Serverless (RPU-based, auto-scaling); distribution keys and sort keys still matter for joins; concurrency scaling for burst queries; Spectrum queries S3 lake data in place; data sharing across clusters/accounts.
- **Athena**: serverless Presto/Trino over S3, per-TB-scanned pricing, workgroups for cost controls; ideal for ad-hoc lake queries, less for high-concurrency BI.
- **Synapse/Fabric**: Synapse dedicated SQL pools (distribution, result-set caching) and serverless pools over ADLS; Microsoft Fabric unifies lakehouse/warehouse on OneLake with Delta format and capacity-unit billing shared across workloads (Power BI, Data Engineering, Real-Time Intelligence).

Modelling and performance: partition by date, cluster/sort by common filters, pre-aggregate hot dashboards, use materialised views with refresh SLAs, and separate workloads (ETL, BI, ad-hoc, ML) into queues/reservations so a data scientist's scan cannot starve executive dashboards. ELT pattern: land raw in lake, transform in-warehouse with dbt-style SQL, test data quality in pipeline.

```
on_demand_query_cost = bytes_scanned_after_pruning × rate_per_TB
provisioned_efficiency = busy_hours / paid_hours   (below ~40% utilisation, serverless usually wins — hypothetical threshold)
```

Governance: row/column security, dynamic masking, lineage (Dataplex, Lake Formation, Purview), query audit logs, and cost attribution by team via labels/workgroups/capacity metrics. Semantic layer (Looker, Power BI datasets, dbt metrics) prevents every dashboard redefining revenue differently.

Migration into a warehouse is mostly modelling work: inventory source reports, rebuild star schemas or wide tables per engine strengths, dual-run old and new pipelines, and reconcile totals to the cent before cutover. Engine-specific SQL (BigQuery arrays/structs, Redshift distribution, Synapse/Fabric T-SQL) accumulates quickly, so keep transformation logic in versioned SQL with tests, and isolate proprietary functions behind views where portability matters. Capacity planning follows the business calendar — month-end close, sales events — with reservations or concurrency scaling arranged before the peak, not during it.

## Worked example

Hypothetical retail analytics: 40 TB warehouse, 500 BI users, morning dashboard peak 200 concurrent queries, nightly ELT loads 500 GB. Serverless on-demand estimate: dashboards scan pruned partitions ~2 GB each × 20k queries/day = 40 TB scanned/day ≈ $200/day at $5/TB list (hypothetical) — before caching. Provisioned alternative: cluster sized for peak concurrency idles at night. Chosen design: serverless with materialised views for top dashboards (scan → MBs), result caching, reservations/slots for predictable BI concurrency, ad-hoc workgroup with per-query scan caps (e.g. 1 TB) and alerts. Cost per dashboard view becomes the tracked unit, reviewed monthly with the business.

## Comparisons & trade-offs

| Dimension | Redshift / Athena | BigQuery | Synapse / Fabric |
|---|---|---|---|
| Billing | Cluster/RPU hours; Athena per TB | Per TB scanned or slots/editions | DWU/capacity units; serverless per TB |
| Storage | Managed (RA3) / S3 lake | Colossus, separated | ADLS/OneLake Delta |
| Concurrency mgmt | WLM queues, concurrency scaling | Slot reservations, fair scheduling | Resource classes, capacity smoothing |
| Lake integration | Spectrum, Iceberg | External/BigLake tables | Native Delta lakehouse |
| BI gravity | QuickSight | Looker, Sheets | Power BI |

## Failure modes & traps

Unpartitioned tables scanned whole by every dashboard; SELECT * in BI tools; ETL and BI sharing one queue; sort/distribution keys chosen once and never revisited as data grows; cost alerts after the month-end surprise query; semantic definitions diverging across dashboards; PII copied into warehouse without masking or retention policy.

## Interview follow-ups

**Q: BigQuery on-demand vs slots?** A: On-demand for spiky/varied load; slots/editions when sustained scan volume makes per-TB pricing exceed reserved capacity — compute crossover from query history.

**Q: Warehouse vs lakehouse here?** A: Warehouse for governed BI concurrency; lakehouse storage underneath (Iceberg/Delta) keeps engine optionality — Fabric/BigLake/S3 Tables blur the line deliberately.

**Q: Slow dashboard diagnosis?** A: Bytes scanned, partition pruning, join distribution/skew, concurrency queueing, cache hit rate — in that order, from query history.

**Q: Real-time analytics?** A: Streaming ingest into warehouse (BigQuery streaming, Redshift streaming ingestion, Fabric Real-Time) or a dedicated OLAP store; state freshness SLA vs cost.

**Q: Data quality gates?** A: Tests on freshness, uniqueness, referential integrity in ELT; quarantine bad partitions; publish data SLAs per table.

## Cheat sheet

- BigQuery/Athena: pay per scan — pruning and caching are cost controls.
- Redshift/Synapse provisioned: utilisation decides value; serverless variants soften it.
- Partition by date, cluster by filter, materialise hot dashboards.
- Separate ETL/BI/ad-hoc workloads; cap per-query scans.
- Semantic layer + lineage + masking = governed analytics.

## Primary sources


- AWS Documentation, Choosing an AWS compute service (EC2, Lambda, ECS/EKS, Fargate, Batch): https://docs.aws.amazon.com/decision-guides/latest/decision-guides/choosing-aws-compute-service.html?tag=sekin0c-20
- Google Cloud Documentation, Gemini Enterprise Agent Platform name changes (Vertex AI -> Agent Platform, Agent Engine -> Agent Runtime, Vertex AI Search -> Agent Search, Vector Search 2.0 -> Agent Retrieval): https://cloud.google.com/gemini-enterprise-agent-platform/vertex-ai-name-changes
- Microsoft Learn, What is Foundry IQ? (Azure AI Search is now Foundry IQ; agentic retrieval): https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/what-is-foundry-iq
- Microsoft Learn, Migration methods for Azure Synapse dedicated SQL pools to Fabric Data Warehouse: https://learn.microsoft.com:443/en-us/fabric/data-warehouse/migration-synapse-dedicated-sql-pool-methods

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

## Deep dive — derivations, edge cases and decision rules

### Concurrency queueing, not scan speed, sets dashboard latency

Warehouse capacity is usually bought as slots, RPUs, DWUs, or Fabric capacity units, all of which bound how many queries run at once. If each dashboard query occupies $s$ slots for $d$ seconds and queries arrive at rate $\lambda$, utilisation is

$$\rho = \frac{\lambda s d}{S}, \qquad W_{queue} \propto \frac{\rho}{1-\rho}$$

for total slots $S$. The queueing term is the trap: moving from $\rho=0.7$ to $\rho=0.9$ multiplies waiting roughly fourfold, so a warehouse that looks $90\%$ busy on a chart feels broken to users. Partition pruning and clustering attack $d$ (bytes scanned), materialised views attack both $s$ and $d$, and result caching removes the query entirely; adding slots attacks only the denominator and is the most expensive lever. On-demand per-TB pricing inverts the risk: latency is elastic, but a single unpruned query scanning $20$ TB at a hypothetical USD 5/TB costs USD 100 and, repeated by a dashboard auto-refresh every minute, USD 144,000/month.

### Second example: month-end finance close

Suppose a hypothetical finance team closes the books over three days: $120$ analysts run reconciliation queries against a $60$ TB ledger warehouse, each query scanning a pruned $8$ GB and taking $20$ seconds on $10$ slots. Peak arrival is $6$ queries/second, demanding $6 \times 10 \times 20 = 1{,}200$ slot-seconds per second, i.e. $1{,}200$ slots at $\rho=1$; reserving $1{,}700$ slots gives $\rho \approx 0.7$ and tolerable queueing. Sensitivity: if analysts drop the date filter and scans rise to $80$ GB with $120$-second runtimes, slot demand becomes $6 \times 10 \times 120 = 7{,}200$, and the same reservation sits at $\rho > 4$, meaning queues grow unboundedly until people give up — the fix is partition enforcement and per-query byte caps, not a bigger reservation. Conversely, pre-aggregating the ledger to daily account balances cuts scanned bytes to $200$ MB and runtime to $2$ seconds, dropping demand to $120$ slots and letting the close run on a tenth of the capacity. Cost framing follows: on-demand, the close costs $120$ analysts $\times$ $300$ queries $\times$ $8$ GB $\approx 288$ TB scanned, about USD 1,440 at the hypothetical rate, which is trivial beside analyst idle time.

### Edge cases in governed analytics

Materialised views with stale refresh silently present yesterday's revenue during an incident, worse than an error. Row-level security predicates can defeat partition pruning if the policy column is not the partition column, multiplying scan cost for exactly the most sensitive queries. Streaming ingestion into BigQuery, Redshift, or Fabric creates small, unclustered increments that degrade scans until background merge catches up. Capacity smoothing in Fabric-style billing hides short bursts but throttles sustained overuse later, confusing teams that load-test for five minutes. Semantic-layer metrics cached at different grains produce two dashboards disagreeing by rounding, eroding trust disproportionately.

### Decision rules

- If sustained $\rho$ exceeds $0.75$ during business peaks, then add reservations or cut scanned bytes before users report slowness; queueing is already nonlinear.
- If a dashboard scans more than $1$ TB per refresh, then require materialisation or result caching before it reaches production.
- If month-end or event peaks exceed $3\times$ normal concurrency, then prefer elastic/on-demand capacity for the peak window over year-round reservations.
- If row-security filters cannot prune partitions, then repartition by the security dimension or accept and budget the multiplied scan cost.

Freshness requirements should be priced explicitly rather than assumed. Moving from hourly batch loads to five-minute streaming ingestion typically multiplies pipeline complexity and warehouse merge cost while benefiting only dashboards that genuinely act within the hour. A useful exercise is labelling every dashboard with the decision it informs and the latency that decision tolerates; in most estates, under $10\%$ of reports justify streaming, and the rest run happily on hourly or daily loads. That labelling exercise often saves more capacity than any engine tuning, and it gives the warehouse team a defensible answer when every team requests real-time by default.

### Sources

- [BigQuery partitioned tables](https://cloud.google.com/bigquery/docs/partitioned-tables)
- [Amazon Redshift database developer guide](https://docs.aws.amazon.com/redshift/latest/dg/welcome.html)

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

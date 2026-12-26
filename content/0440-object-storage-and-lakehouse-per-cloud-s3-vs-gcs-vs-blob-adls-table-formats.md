---
title: Object storage and lakehouse per cloud: S3 vs GCS vs Blob/ADLS + table formats
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 440
---
# Object storage and lakehouse per cloud: S3 vs GCS vs Blob/ADLS + table formats

> 18.3 Data, messaging & edge per cloud · Priority P1

## Definition

Object storage — S3, Cloud Storage (GCS), Azure Blob/ADLS Gen2 — is the durable, cheap foundation for data lakes, backups, artifacts and static content. Lakehouse table formats (Apache Iceberg, Delta Lake, Hudi) layer transactions, schema evolution and time travel over Parquet files in object storage, queried by engines like Athena, BigQuery, Spark, Trino and Fabric/Synapse.

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           | S3 vs GCS vs Blob/ADLS + table formats |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

Object storage inverts database economics: storage is nearly free and infinitely scalable, compute is rented per query. The table format is what makes a pile of files behave like a database table — atomic commits, partition pruning and safe concurrent writers — without moving data into a proprietary warehouse.

## How it works

Storage classes and lifecycle: hot/standard for active data, infrequent-access and archive tiers (Glacier, Archive storage, Azure Archive) at steep discounts with retrieval latency/cost; lifecycle policies transition and expire objects automatically. Durability is engineered via erasure coding/replication across AZs (11 nines design targets); availability and consistency: strong read-after-write consistency is now standard on S3/GCS/Blob. Versioning, object lock/immutability (S3 Object Lock, GCS retention policies, Azure immutable blob) protect against deletion and ransomware.

Lakehouse mechanics: data files (Parquet) plus metadata (Iceberg manifests/snapshots, Delta transaction log) define table state; writers commit atomically by swapping metadata pointers; readers see consistent snapshots; compaction merges small files; partition evolution and hidden partitioning (Iceberg) avoid directory-layout lock-in. Catalogs (AWS Glue Data Catalog, BigQuery metastore/Dataplex, Unity Catalog, Microsoft Fabric OneLake) govern discovery, access and lineage.

Per-cloud shape:
- **AWS**: S3 + Iceberg/Delta, Athena serverless SQL, EMR/Glue Spark, Redshift Spectrum; S3 Tables (managed Iceberg) and Table Buckets simplify maintenance.
- **GCP**: GCS + BigQuery (external tables over Iceberg/Delta, BigLake for governance), Dataproc Spark, Dataflow; BigQuery native storage vs lakehouse openness is the recurring decision.
- **Azure**: ADLS Gen2 (hierarchical namespace) + Delta Lake native to Fabric/Synapse/Databricks, OneLake as the unified store, PolyBase/external tables for SQL engines.

Governance: fine-grained access at table/row/column level (Lake Formation, BigLake/Dataplex, Purview + Fabric), encryption with CMK, and data-quality checks on ingest. Small-file problem, partition skew and un-compacted delete files are the performance killers; table maintenance (compaction, snapshot expiry, orphan cleanup) is a scheduled job, not an afterthought.

```
scan_cost ≈ bytes_scanned × per_TB_rate   (partition pruning + column projection cut bytes_scanned 10–100×)
storage_cost ≈ GB_months × class_rate      (archive ≈ 1/20th of standard, retrieval priced separately)
```

Ingestion patterns shape the lake: batch file drops with manifest checks, streaming micro-batches committing every few minutes, and CDC streams applying upserts/deletes through the table format. Each needs schema contracts — producers version their schemas, consumers tolerate additive change, breaking change ships as a new table version. Data-quality expectations (row counts, null rates, referential checks) run on every commit and quarantine failing partitions instead of poisoning downstream dashboards. Lineage from source to dashboard, captured by the catalog, turns 'why is this number wrong' from archaeology into a lookup.

## Worked example

Hypothetical clickstream lake: 2 TB/day raw JSON → Parquet/Iceberg partitioned by date/hour, ~300 GB/day compressed. Retention: hot 90 days (~27 TB), infrequent 1 year, archive beyond. Queries: Athena/BigQuery on-demand scanning pruned partitions — a daily aggregation touching 300 GB costs roughly $1.50 at $5/TB (hypothetical list) versus a provisioned warehouse cluster idling. Streaming ingest via Kinesis/Dataflow/Event Hubs into Iceberg with 5-minute commits; compaction hourly; schema evolution handled by format, with contract tests on producers. The design review focuses on partition cardinality (hourly = 8,760 partitions/year, fine; per-user partitioning would explode metadata).

## Comparisons & trade-offs

| Dimension | S3 | GCS | Blob / ADLS Gen2 |
|---|---|---|---|
| Namespace | Flat (+ S3 Express directory buckets) | Flat (+ hierarchical namespace option) | Flat Blob; hierarchical ADLS |
| Table format gravity | Iceberg (S3 Tables), Delta | Iceberg/Delta via BigLake | Delta native (Fabric/Databricks) |
| Serverless SQL | Athena | BigQuery | Synapse serverless / Fabric |
| Immutability | Object Lock | Retention policies, bucket lock | Immutable blob policies |
| Archive tier | Glacier Flexible/Deep Archive | Archive storage | Archive access tier |

## Failure modes & traps

Thousands of tiny files from streaming writers without compaction; partition explosion; lifecycle rules deleting data under legal hold; public bucket policies and pre-signed URL leakage; treating object storage as a filesystem for random writes; no catalog/governance so the lake becomes a swamp of unknown tables; egress costs when compute lives in another cloud/region than the data.

## Interview follow-ups

**Q: Iceberg vs Delta vs Hudi?** A: Iceberg for engine neutrality and partition evolution; Delta where Databricks/Fabric is the platform; Hudi for upsert-heavy CDC patterns — all provide ACID over object storage.

**Q: Lakehouse vs warehouse?** A: Lakehouse for openness, mixed engines, ML access to raw data; warehouse for governed BI performance and simplicity; many estates run both with shared storage.

**Q: GDPR deletion in a lake?** A: Partition/bucket by subject where feasible, delete files via format-level deletes plus compaction to physically purge, crypto-shredding for archive tiers.

**Q: Consistency for concurrent writers?** A: Optimistic concurrency on metadata commits; partition writers by key range to reduce conflicts; test conflict retry behaviour.

**Q: Cost control?** A: Lifecycle tiers, compaction, partition pruning, query result caching, per-team scan budgets and alerts.

## Cheat sheet

- S3/GCS/Blob: 11-nines durability design, strong consistency, lifecycle tiers.
- Iceberg/Delta/Hudi add ACID, time travel, schema evolution over Parquet.
- Compaction and snapshot expiry are mandatory maintenance jobs.
- Scan cost = bytes after pruning; partition design is cost design.
- Catalog + fine-grained access prevents data swamp.

## Primary sources


- AWS Documentation, Choosing an AWS compute service (EC2, Lambda, ECS/EKS, Fargate, Batch): https://docs.aws.amazon.com/decision-guides/latest/decision-guides/choosing-aws-compute-service.html?tag=sekin0c-20
- Google Cloud Documentation, Gemini Enterprise Agent Platform name changes (Vertex AI -> Agent Platform, Agent Engine -> Agent Runtime, Vertex AI Search -> Agent Search, Vector Search 2.0 -> Agent Retrieval): https://cloud.google.com/gemini-enterprise-agent-platform/vertex-ai-name-changes
- Microsoft Learn, What is Foundry IQ? (Azure AI Search is now Foundry IQ; agentic retrieval): https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/what-is-foundry-iq

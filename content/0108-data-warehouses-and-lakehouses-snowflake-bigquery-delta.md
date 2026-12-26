---
title: Data warehouses and lakehouses (Snowflake/BigQuery/Delta)
group: 5 · Databases
order: 108
---
# Data warehouses and lakehouses (Snowflake/BigQuery/Delta)

> 5.3 Database types & specialised stores · Priority P1
## Definition

A data warehouse is a central analytical database — Snowflake, BigQuery, Redshift — storing structured data from many sources in columnar form, optimised for large SQL analytics with separated storage and compute. A lakehouse combines warehouse capabilities (ACID transactions, schema enforcement, time travel) with data-lake economics (open formats like Delta Lake, Apache Iceberg, Hudi on object storage), so the same data serves SQL analytics, ML, and streaming without copies. Both exist because analytical workloads need scale, concurrency, and governance that transactional databases and raw file dumps cannot provide.

## Intuition

A data lake without table formats is a warehouse yard of unlabelled pallets: cheap to dump files, miserable to query reliably — no transactions, schema drift, partial writes visible to readers. A traditional warehouse is a managed building: organised, transactional, queryable, but proprietary storage and compute pricing. The lakehouse puts warehouse discipline on lake storage: a transaction log over Parquet files in object storage records exactly which files constitute the table at each version, giving ACID commits, schema evolution, and time travel, while any engine (Spark, Trino, DuckDB, warehouse external tables) can read the same open format.

## Diagram

```text
Sources --ETL/CDC--> Object storage (columnar files)
                       + table format (Delta/Iceberg: ACID, schema)
Compute (Snowflake WH / BigQuery slots) scales separately from storage
Warehouse: managed SQL analytics. Lakehouse: open files + table layer.
```

## How it works

**Separation of storage and compute.** Data lives in object storage (S3/GCS) as columnar files; compute clusters spin up per query/workload and scale independently. Snowflake virtual warehouses, BigQuery slots: concurrency and cost are managed by allocating compute, not by buying bigger storage nodes. Caching layers (local SSD, result cache) hide object-storage latency for hot data.

**Table formats.** Delta Lake/Iceberg/Hudi add a metadata/transaction log over Parquet/ORC files: atomic commits (append log entry pointing to new files), snapshot isolation for readers, schema enforcement/evolution, partition evolution (Iceberg), time travel to prior versions, and maintenance operations (compaction of small files, vacuum of old versions). This is the layer that makes object storage behave like a database table.

**Partitioning and clustering.** Physical layout decides scan cost: partition by date (and maybe tenant/region) so queries prune files; cluster/sort within partitions by frequently filtered columns (Snowflake clustering keys, BigQuery clustering, Iceberg sort orders) so zone maps skip row groups. Over-partitioning creates small-file explosions; under-partitioning scans everything. Cost models reward pruning: BigQuery bills bytes scanned, Snowflake bills compute time — both punish full scans.

```
table = Parquet files in object storage + transaction log (Delta/Iceberg)
commit: write new files, atomically append log entry -> new table version
query: read log snapshot -> file list -> prune by partition/stats -> scan columns
time travel: read log as of version/timestamp T
```

**Ingestion and modelling.** Batch ELT (load raw, transform in warehouse with dbt-style SQL) dominates; streaming ingestion (Snowpipe, BigQuery streaming, Kafka → lakehouse) for fresher data. Modelling: raw/bronze → cleaned/silver → business/gold layers (medallion), or dimensional star schemas for BI. Governance: catalogs, lineage, access control at table/column/row level, data quality tests in pipelines.

**Concurrency and cost management.** Warehouses isolate workloads (separate virtual warehouses/queues for BI vs data science vs ETL), cache results, and auto-suspend idle compute. The operational skill is cost governance: query tagging, scan limits, materialised views/aggregates for repeated dashboards, and partitioning discipline.

## Worked example (hypothetical)

Hypothetical: a retailer, orders/events from OLTP and apps, 5 TB/day raw events, analysts and dashboards querying 2 years of history. Lakehouse design: events land in object storage as Iceberg tables partitioned by date, clustered by user_id; CDC from orders DB merges into a Delta/Iceberg orders table with upserts; dbt models build gold tables (daily revenue by category) incrementally. A dashboard query over 90 days prunes to 90 date partitions and scans only needed columns — gigabytes, not the petabyte corpus — returning in seconds from a modest compute cluster that auto-suspends after. Time travel answers "what did the orders table look like before yesterday's bad ETL load" and enables rollback. Cost comparison stated honestly: object storage is cheap per TB-month; compute dominates, so partition/cluster discipline and result caching are where money is saved.

## Comparisons & trade-offs

| Dimension | Warehouse (Snowflake/BigQuery) | Lakehouse (Delta/Iceberg on S3) | Raw data lake |
|---|---|---|---|
| Storage | Managed, columnar | Open Parquet + txn log | Files, any format |
| ACID/time travel | Yes | Yes, via table format | No |
| Engines | Vendor SQL | Spark/Trino/DuckDB/warehouse | Anything, unreliably |
| Governance | Built-in catalog/controls | Catalog layer added | DIY, often absent |
| Cost shape | Compute + managed storage | Cheap storage, engine compute | Cheapest storage, highest chaos |
| Best fit | BI/SQL analytics, governed | Mixed SQL+ML+streaming, open | Landing zone only |

## Failure modes & traps

- **Small-file explosion** from streaming writes without compaction — metadata and scan overhead explode.
- **No partitioning/clustering discipline:** every dashboard scans the full corpus; cloud bills follow.
- **Schema drift in raw lakes** breaking downstream models silently; table formats plus contracts prevent it.
- **Treating warehouse as OLTP:** point updates and high-frequency small writes are slow/expensive there.
- **Unbounded time-travel retention** keeping every old file version forever; vacuum with a retention policy.
- **Governance afterthought:** PII spread across layers without column-level controls or lineage.

## Interview follow-ups

**Q: Warehouse vs lakehouse?** A: Warehouse is managed storage+compute for SQL analytics; lakehouse adds ACID table formats over open object storage so SQL, ML, and streaming share one copy.

**Q: How do Delta/Iceberg give ACID on object storage?** A: A transaction log records atomic commits referencing immutable data files; readers use a consistent snapshot of the file list, enabling isolation and time travel.

**Q: Why partition and cluster?** A: Pruning: queries skip files/row groups outside filter ranges, cutting scanned bytes and compute cost by orders of magnitude.

**Q: Separation of storage/compute benefits?** A: Scale each independently, isolate workloads on separate compute, suspend idle compute, share one storage copy across teams.

**Q: Ingestion freshness options?** A: Batch ELT (hours), micro-batch/streaming (seconds–minutes) at higher cost/complexity; choose per table's decision latency need.

## Cheat sheet

- Warehouse = governed columnar analytics, storage/compute separated.
- Lakehouse = ACID table format (Delta/Iceberg) over Parquet in object storage.
- Partition/cluster for pruning; scan cost is the bill.
- Medallion layers, compaction, vacuum, and governance are the operating discipline.

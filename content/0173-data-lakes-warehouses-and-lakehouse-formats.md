---
title: Data lakes, warehouses and lakehouse formats
group: 8 · Storage & files
order: 173
---
# Data lakes, warehouses and lakehouse formats

## Definition
A data lake stores raw data in open formats (Parquet, ORC, JSON, CSV) on cheap object storage, schema applied on read. A data warehouse stores modelled, structured data in proprietary columnar storage optimised for SQL analytics (Snowflake, BigQuery, Redshift). A lakehouse combines them: open table formats (Apache Iceberg, Delta Lake, Apache Hudi) add transactions, schema evolution, and time travel on top of lake files, so multiple engines (Spark, Trino, Flink, DuckDB) query the same tables with warehouse-like guarantees.

## Intuition
The lake's promise was "store everything cheaply, figure out structure later"; its failure mode was the data swamp — uncatalogued files nobody trusts. The warehouse's promise was governed, fast SQL; its cost was proprietary storage and loading pipelines. Lakehouse formats move the warehouse's table management (ACID, snapshots, partition pruning) into an open metadata layer over files you own, so storage stays cheap and engines become interchangeable.

## Diagram

```
[Sources] --> [Lake: raw files on object storage]
                    |  Iceberg/Delta/Hudi table format
                    v
              [Lakehouse tables] <--SQL-- [Warehouse / query engines]
```

## How it works / Formal theory
Parquet is the workhorse file format: columnar layout, dictionary/RLE encoding, predicate pushdown via min/max statistics per row group, so a query filtering on date reads only relevant column chunks. Iceberg adds a metadata tree: table metadata → snapshot → manifest list → manifests → data files, enabling atomic commits (swap the metadata pointer), partition evolution without rewriting data, hidden partitioning (partition by `day(ts)` while querying on `ts`), and time travel to prior snapshots. Delta Lake uses a transaction log (`_delta_log`) of JSON/Parquet actions with similar guarantees and `OPTIMIZE`/`VACUUM` maintenance. Hudi emphasises upserts and incremental processing with copy-on-write or merge-on-read. Small files are the universal performance killer: streaming writes create thousands of tiny Parquet files; compaction jobs merge them to target sizes (128–512 MB). Z-ordering/clustering co-locates rows by commonly filtered columns to improve data skipping.

```
scan cost ≈ files_touched x columns_read x bytes_per_column_after_pruning
partition pruning + column pruning + statistics skipping multiply together
```

Catalogs (Hive Metastore, AWS Glue, Unity Catalog, Polaris) register tables and govern access; without a catalog and ownership, a lake decays into a swamp regardless of format.

## Worked example
Hypothetical: clickstream lands 2 TB/day as JSON. Stored raw for 90 days: 180 TB. Converted to Parquet with compression, roughly 8:1, about 22 TB — at a hypothetical $0.023/GB-month, $520/month versus $4,140. An Iceberg table partitioned by day and clustered by user_id: a query for one user's last 7 days prunes to 7 partitions, skips files via user_id statistics, reads 3 of 40 columns, and scans perhaps 200 MB instead of 1.7 TB. Streaming ingestion writes 1-minute micro-batches creating 1,440 small files/day; an hourly compaction merges them into ~500 MB files, keeping query planning fast. A bad pipeline writes corrupt rows at 03:00; time travel queries the 02:00 snapshot while the table is rolled back, something a plain file lake cannot do atomically.

Governance is where lakehouses earn or lose trust: table-level access control, row/column masking, audit logs of who queried what, and lineage from raw ingestion to dashboard. Open formats make it possible for several engines to bypass a single vendor's governance, so the catalog must be the enforcement point every engine respects; otherwise openness becomes an access-control hole.

## Comparisons & trade-offs

| Aspect | Data lake (files) | Warehouse | Lakehouse (Iceberg/Delta) |
|---|---|---|---|
| Storage | Object, open formats | Proprietary, managed | Object, open formats |
| Transactions | None | Full ACID | ACID via metadata/log |
| Schema | On read, drift-prone | On write, governed | Evolution with enforcement |
| Engines | Many, inconsistent | One vendor SQL | Many, shared tables |
| Cost shape | Cheap storage, DIY ops | Storage + compute credits | Cheap storage + engine compute |
| Time travel | Manual copies | Vendor feature | Snapshot-based, open |

## Failure modes & traps
- Small-file explosion from streaming/micro-batch writes without compaction; query planning dominates.
- Partitioning by high-cardinality columns (user_id) creating millions of partitions and metadata blowup.
- No catalog, ownership, or data-quality checks: the swamp returns with better file formats.
- Treating lakehouse tables as OLTP: row-level updates are merge operations rewriting files, not cheap point writes.
- Schema drift in raw ingestion breaking downstream tables silently; enforce contracts at the bronze→silver boundary.
- Vacuum/retention deleting files still referenced by snapshots other engines are reading.

## Interview follow-ups
**Q1: Lakehouse vs warehouse for a new analytics platform?** Lakehouse if open formats, multi-engine access, ML workloads, and storage cost matter; warehouse if managed simplicity and SQL performance with one vendor are paramount. Many firms run both.
**Q2: How does Iceberg make commits atomic on object storage?** Writers create new data/manifest files, then atomically swap the table metadata pointer (compare-and-swap in the catalog); readers see old or new snapshot, never a mix.
**Q3: Queries got slow as data grew. First checks?** File sizes/counts, partition pruning actually happening, clustering on filter columns, statistics freshness.
**Q4: Medallion (bronze/silver/gold) — what problem does it solve?** Separates raw ingestion, cleaned/conformed data, and business aggregates so quality gates and reprocessing have clear boundaries.

## Cheat sheet
- Parquet columnar + statistics = column and predicate pruning.
- Iceberg/Delta/Hudi add ACID, snapshots, time travel over lake files.
- Compact small files to 128–512 MB; partition by low-cardinality time/region.
- Hidden partitioning and partition evolution are Iceberg strengths.
- Catalog + ownership + quality checks prevent the swamp.
- Lakehouse is analytics, not OLTP point updates.

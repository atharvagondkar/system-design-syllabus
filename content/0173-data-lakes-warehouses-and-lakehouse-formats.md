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

## Deep dive — derivations, edge cases and decision rules

Lakehouse performance is governed by how much data a query can avoid reading, and the three pruning layers multiply. If partition pruning keeps a fraction $f_p$ of files, column pruning keeps $f_c$ of bytes within files, and row-group statistics skip a fraction $1 - f_s$ of the remainder, scanned bytes for table size $S$ are

$$\text{scanned} = S \cdot f_p f_c f_s$$

Each factor is engineered separately: partitioning by day gives $f_p = 1/365$ for a one-day query on a year of data; selecting 4 of 60 columns gives $f_c \approx 0.07$; clustering by the filter column makes min/max statistics tight so $f_s$ can fall below 0.1. Combined, a query can touch $10^{-5}$ of the table, which is why lakehouse SQL rivals warehouses on selective queries and why unselective full scans remain scan-bound on raw object-storage bandwidth. The metadata side has its own cost model: planning time grows with manifest entries, roughly $O(F)$ in file count $F$, so a table of 2 million small files spends minutes listing and opening manifests before reading a byte. Compaction targets file sizes where per-file overhead (a GET request, footer parse, task scheduling) is under about 1% of read time; with 100 MB/s per-stream reads and ~50 ms overhead, that means files above roughly 128 MB, hence the familiar 128–512 MB target.

Hypothetical second example: a fraud-events table holds 40 TB of Parquet across 3 years, partitioned by day, clustered by account_id within each day. An investigator queries one account over 90 days, selecting 6 of 80 columns. Partition pruning keeps $90/1095 \approx 8.2\%$ of files; column pruning keeps about 7.5% of bytes; account clustering means statistics skip most row groups, say $f_s = 0.05$. Scanned data $\approx 40\ \mathrm{TB} \times 0.082 \times 0.075 \times 0.05 \approx 12$ GB, a few seconds of scan. Remove clustering and $f_s$ rises toward 1: the same query scans about 246 GB. Remove day partitioning too and it scans 3 TB. Sensitivity runs the other way for writes: streaming ingestion committing every minute creates 1,440 snapshots and small files per day, so manifest size and snapshot expiry become the operational cost, and an hourly compaction rewriting 60 files into one is not optional polish but the thing keeping planning time flat. If compaction falls a day behind, file count grows by ~1,400 and every query pays for it.

Edge cases are mostly about correctness under concurrency and evolution. Two writers committing simultaneously to Iceberg resolve by optimistic concurrency: one retries against the new snapshot, and retry storms appear when many streaming writers share one table — partition writers by key or use separate tables with a union view. Schema evolution that renames a column is safe in Iceberg because fields carry IDs, but the same rename in a plain Parquet lake silently breaks readers matching by name. Time travel is bounded by snapshot retention: expiring snapshots to save storage also deletes the rollback window, and vacuum must not remove files still referenced by a snapshot a long-running query is reading. Row-level deletes via merge-on-read accumulate delete files; a table with heavy GDPR deletes can end up scanning delete files comparable in size to data files until compaction rewrites them.

Decision rules: partition only on columns with cardinality in the hundreds-to-thousands range (day, region), never on user or account IDs. Compact when average file size falls below 64 MB or file count per partition exceeds a few thousand. Cluster or Z-order on the one or two columns appearing in selective filters. Keep snapshot retention at least as long as your bad-pipeline detection time, typically 7 days. Choose a warehouse instead when concurrent interactive SQL with strict latency SLAs dominates and multi-engine access is hypothetical; choose lakehouse when ML training, streaming ingestion, or storage cost at petabyte scale is real.

### Sources
- [Apache Iceberg documentation](https://iceberg.apache.org/docs/latest/)
- [Apache Parquet documentation](https://parquet.apache.org/docs/)## Cheat sheet
- Parquet columnar + statistics = column and predicate pruning.
- Iceberg/Delta/Hudi add ACID, snapshots, time travel over lake files.
- Compact small files to 128–512 MB; partition by low-cardinality time/region.
- Hidden partitioning and partition evolution are Iceberg strengths.
- Catalog + ownership + quality checks prevent the swamp.
- Lakehouse is analytics, not OLTP point updates.

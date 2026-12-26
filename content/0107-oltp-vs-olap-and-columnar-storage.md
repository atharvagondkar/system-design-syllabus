---
title: OLTP vs OLAP and columnar storage
group: 5 · Databases
order: 107
---
# OLTP vs OLAP and columnar storage

> 5.3 Database types & specialised stores · Priority P0
## Definition

OLTP (online transaction processing) workloads are many small, concurrent reads and writes touching few rows each — place order, update balance, fetch profile — demanding low latency and strong consistency. OLAP (online analytical processing) workloads are few, large queries scanning and aggregating millions to billions of rows — revenue by region by month — demanding throughput over latency. Row-oriented storage serves OLTP by keeping a row's columns together for fast point access; columnar storage serves OLAP by keeping each column's values together, so aggregations read only needed columns, compressed, and process them vectorised.

## Intuition

A row store is a filing cabinet of complete folders: grabbing one customer's folder is instant, but computing average order value means opening every folder to read one number. A column store is a set of ledgers, one per attribute: all order values in one column, all dates in another. Summing values reads one slim, highly compressible column sequentially — but reconstructing one complete order means gathering entries from every ledger. Neither layout is better; they are optimised for opposite access shapes, which is why running analytics on the transactional database hurts both: scans evict the cache and consume I/O that point queries need.

## Diagram

```text
OLTP: row store, point reads/writes, txns     [orders, payments]
OLAP: columnar, scan billions, aggregate few columns [dashboards]
ETL/CDC: OLTP --stream/batch--> warehouse/lakehouse for analytics
Do not run heavy analytics on the transactional primary.
```

## How it works

**Row layout.** Pages hold whole rows; indexes locate rows by key; updates modify rows in place (with MVCC versions). Point queries touch one or few pages. Analytical scans read every column of every row, most bytes wasted, and row-by-row execution overhead dominates.

**Columnar layout.** Each column stored separately, often sorted/clustered by key columns, with dictionary encoding (low-cardinality strings → small ints), run-length encoding (sorted columns compress dramatically), delta encoding, and lightweight compression (LZ4/Zstd). A query `SELECT region, SUM(amount) FROM orders WHERE year=2026 GROUP BY region` reads only region and amount columns, skips row groups via min/max zone maps, and processes batches vectorised (SIMD-friendly) — 10–100x faster than row scans on such queries is common. Updates are the weakness: changing one row touches every column file, so columnar stores batch writes, use delta/merge stores, or accept append-mostly workloads.

```
row store point query:    index -> 1 page -> whole row        (fast)
row store aggregation:    scan all pages, all columns         (slow)
columnar aggregation:     scan 2 compressed columns, vectorised (fast)
columnar point query:     gather row from N column files      (slow)
```

**HTAP and hybrids.** Systems blur the line: Postgres with columnar extensions, MySQL HeatWave, SQL Server columnstore indexes on row tables, TiDB with row (TiKV) + columnar (TiFlash) replicas, SingleStore, DuckDB for embedded analytics. The pattern: keep transactional layout for writes, maintain a columnar copy/replica for analytics, synced continuously. Cloud warehouses separate storage/compute so analytical scans never contend with OLTP at all.

**Workload separation in practice.** The standard architecture: OLTP database → CDC/streaming or batch ETL → warehouse/lakehouse for OLAP, with freshness from seconds (streaming) to hours (batch) chosen by need. Read replicas absorb light reporting but are still row stores; heavy analytics on replicas still evicts cache and inflates lag. Naming the separation, and its freshness trade-off, is the core interview point.

**Metrics that differ.** OLTP: p99 latency, transactions/sec, lock contention. OLAP: scan throughput (GB/sec), query concurrency under large scans, cost per query (bytes scanned). Optimising one set with the other's techniques — indexes for analytics, denormalised wide tables for transactions — usually disappoints.

## Worked example (hypothetical)

Hypothetical: orders table, 2 billion rows, 30 columns, ~200 bytes/row = 400 GB row-store. Finance query: monthly revenue by category for 2026. On the OLTP primary this scans 400 GB, runs minutes, evicts buffer pool, and p99 checkout latency triples — an outage caused by a report. In a columnar warehouse, the query reads category, amount, and date columns only: with dictionary/RLE compression perhaps 8–15 GB scanned, zone maps skip other years' row groups, result in seconds, zero OLTP impact. Cost: ETL/CDC pipeline keeping the warehouse minutes-fresh, plus duplicated storage. The same warehouse is hopeless for "fetch order 12345 and update its status" — point updates are the OLTP store's job. Architecture answer: both stores, each for its workload, pipeline between them, freshness stated.

## Comparisons & trade-offs

| Dimension | OLTP / row store | OLAP / columnar |
|---|---|---|
| Query shape | Point reads/writes, few rows | Scans, joins, aggregations |
| Latency goal | Milliseconds, p99-critical | Seconds, throughput-critical |
| Storage | Whole rows in pages | Per-column, compressed/encoded |
| Updates | In-place, transactional | Batched/append, merge-based |
| Compression | Modest | 5–20x on sorted/dictionary columns |
| Examples | Postgres, MySQL | BigQuery, Snowflake, ClickHouse, DuckDB |

## Failure modes & traps

- **Analytics on the OLTP primary** evicting cache and spiking transactional latency.
- **Point queries/updates on columnar stores** gathering rows from many column files.
- **Expecting real-time freshness from batch ETL** without stating the lag contract.
- **Over-indexing OLTP for reports** instead of separating workloads.
- **Wide denormalised tables in OLTP** importing OLAP modelling into transactional paths.
- **Ignoring scan cost** in cloud warehouses: unpartitioned queries scanning terabytes per dashboard refresh.

## Interview follow-ups

**Q: Why is columnar storage faster for analytics?** A: Reads only needed columns, compression/encoding shrinks I/O, zone maps skip row groups, and vectorised batch processing cuts per-row overhead.

**Q: Why not run reports on a read replica?** A: Light reporting yes; heavy scans still evict cache, inflate replication lag, and run row-layout scans — separation to a warehouse is the scalable answer.

**Q: What is HTAP?** A: Hybrid systems maintaining row and columnar layouts (or replicas) so transactions and analytics coexist, trading complexity and freshness for one-system convenience.

**Q: How fresh can OLAP data be?** A: Streaming CDC gets seconds-level lag; batch ETL hours. Choose per use case and state the contract.

**Q: Columnar update weakness?** A: One row update touches every column segment; columnar stores batch/merge writes and favour append-mostly data.

## Cheat sheet

- OLTP = few rows, low latency, row layout; OLAP = many rows aggregated, columnar layout.
- Columnar wins via column pruning, compression, zone maps, vectorisation.
- Separate workloads: OLTP → CDC/ETL → warehouse, freshness stated.
- Analytics on the primary is an availability risk, not a convenience.

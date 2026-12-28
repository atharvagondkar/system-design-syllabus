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

## Deep dive — derivations, edge cases and decision rules

### Mechanism: I/O amplification in both directions

The layout trade is quantifiable as bytes touched per query. A row-store aggregation over $N$ rows of width $W$ reads $N\cdot W$ bytes even if it needs one 8-byte column, an amplification of $W/8$ — for a 400-byte row, $50\times$ wasted I/O before caching. A columnar scan reads only projected/filter columns, each compressed by factor $c$ (dictionary/RLE often $5$–$20\times$ on low-cardinality or sorted data), so bytes read fall to roughly $N\cdot 8/c$ per column. Zone maps add pruning: if data is sorted by date and the predicate selects one month of five years, only about $1/60$ of row groups are opened. The reverse amplification hits columnar point updates: updating one row rewrites or delta-merges entries in every column segment, and late materialisation must gather the row from $W$ column files. Vectorised execution compounds the scan advantage by processing batches of ~1,024 values per instruction stream, amortising interpretation overhead that row-at-a-time engines pay per row.

$$
\text{row scan bytes}\approx N\cdot W,\qquad \text{column scan bytes}\approx \frac{N\cdot \sum_{\text{needed cols}} w_i}{c}\times\text{pruning fraction}
$$

### Second worked example (hypothetical): clickstream sensitivity

Hypothetical: a clickstream table holds 50 billion events, 40 columns, about 600 bytes/row in row form (30 TB). A funnel query aggregates event type and timestamp over the last 7 days. In columnar form sorted by timestamp, zone maps prune to $7/730$ of two years of data ($\approx 480$ million rows), and only two columns are read: event type dictionary-encoded to ~1 byte/row compressed, timestamp delta-encoded to ~1–2 bytes/row — roughly 1–1.5 GB scanned, seconds on a modest cluster. Sensitivity to sort order is the lesson: if the same table were sorted by user_id instead, timestamp pruning vanishes, the scan reads two years of those columns ($\approx 100$–$150$ GB), and the query costs about $100\times$ more while returning identical results. Sensitivity to selectivity runs opposite for OLTP: fetching one user's last 50 events is a single index probe in the row store, but in the columnar store sorted by timestamp it scans or probes many row groups — which is why user-history screens stay on OLTP/key–value and funnels go columnar. Adding columns hurts row scans linearly (each new 50-byte column adds ~8% scan cost forever) but barely affects columnar queries that never project it.

### Edge cases and failure analysis

High-cardinality string columns (UUIDs, free text) defeat dictionary encoding and RLE, so columnar compression collapses toward $1$–$2\times$ and scan estimates based on other columns mislead. Small, frequent updates fragment columnar segments into many small row groups with poor compression and expensive merges — micro-batch ingestion needs compaction discipline. Late-arriving data landing in old partitions breaks sortedness assumptions and zone-map pruning until rewritten. HTAP replicas lag under write bursts, so "real-time analytics" quietly reads minutes-old data unless freshness is monitored and surfaced. Finally, wide joins between two huge columnar tables shuffle terabytes; denormalised star schemas exist precisely because columnar speed does not repeal network costs.

### Decision rules and thresholds

Separate workloads once analytical scans regularly exceed roughly 1% of table size or reporting queries move OLTP p99 latency measurably. Sort/cluster columnar data by the dominant filter column (usually time); if the top queries filter on incompatible keys, maintain a second sorted copy rather than compromising both. Choose columnar when queries project under about a quarter of columns and aggregate over $10^6$+ rows; choose row when median query touches under ~100 rows by key. Batch columnar writes into chunks of at least tens of thousands of rows to keep segments large and compressible. State the freshness contract (seconds via CDC vs hours via batch) wherever the two stores meet.

### Sources

- [ClickHouse documentation](https://clickhouse.com/docs)
- [PostgreSQL documentation](https://www.postgresql.org/docs/current/)

## Cheat sheet

- OLTP = few rows, low latency, row layout; OLAP = many rows aggregated, columnar layout.
- Columnar wins via column pruning, compression, zone maps, vectorisation.
- Separate workloads: OLTP → CDC/ETL → warehouse, freshness stated.
- Analytics on the primary is an availability risk, not a convenience.

---
title: Time-series databases and downsampling
group: 5 · Databases
order: 105
---
# Time-series databases and downsampling

> 5.3 Database types & specialised stores · Priority P1
## Definition

A time-series database is optimised for timestamped measurements: append-heavy writes, queries over time ranges, aggregations over windows, and retention policies that expire or downsample old data. InfluxDB, TimescaleDB, Prometheus (metrics), and ClickHouse-style columnar stores occupy this space. Downsampling (rollups) pre-aggregates raw points into coarser resolutions — 1-second data into 1-minute averages, then hourly — so long-range queries scan far fewer points and storage stays bounded while recent data retains full fidelity.

## Intuition

Metrics data is a river: it flows in one direction (time), nobody edits last Tuesday's temperature, and questions are always about stretches of the river — average level last hour, peak flow this week. Storing it like general-purpose rows wastes space repeating series names and timestamps that increase predictably, and querying it like OLTP scans oceans of points to compute one average. Time-series engines exploit the shape: compress timestamps and values aggressively (delta-of-delta, XOR encoding), partition by time so old data drops wholesale, and precompute rollups so dashboards read summaries instead of raw floods.

## Diagram

```text
Sensors/events --append--> Time-series store (time-partitioned)
  raw (days) --> downsample 1m/1h aggregates --> long retention
Queries: range + aggregation over time; compression exploits regularity.
Cardinality (unique label sets) is the scaling trap.
```

## How it works

**Data model.** A series is identified by metric name plus tags/labels (host, region, service); points are (timestamp, value) pairs. Cardinality — the number of distinct series — is the scaling axis that bites: tagging by user_id or request_id explodes series count, bloating indexes and memory. This cardinality explosion is the canonical time-series failure, analogous to hot partitions elsewhere. Keep tags low-cardinality; put high-cardinality identifiers in logs/traces, not metrics.

**Storage and compression.** Points are stored columnar per series in time-partitioned chunks/blocks. Timestamps compress via delta-of-delta encoding (regular intervals → near-zero deltas); float values via XOR-based Gorilla compression from Facebook's paper, often achieving ~1–2 bytes/point. Time partitioning enables retention by dropping whole chunks and efficient range pruning. LSM or append-only chunk designs make ingest sequential.

**Downsampling and retention tiers.** Raw data retained briefly (hours–days), rollups progressively coarser and longer:

```
raw 10s points     retain 7 days     (debugging, alerting)
1m rollups (avg/min/max/count)  retain 90 days   (dashboards)
1h rollups         retain 2 years    (capacity planning, SLO history)
storage ratio ≈ (8640 raw/day) vs (1440 1m) vs (24 1h) per series
```

Rollups must store combinable aggregates (sum, count, min, max) rather than averages of averages; percentiles need histograms/sketches retained per bucket. Continuous aggregates (TimescaleDB) or recording rules (Prometheus) maintain rollups incrementally as data arrives, with care for late-arriving points updating already-rolled buckets.

**Query patterns.** Range scans with aggregation windows (`avg over 5m`), rate calculations for counters (`rate(http_requests_total[5m])` handling counter resets), last-point queries, and anomaly/alert evaluation on recent windows. Query cost scales with points scanned, so rollups and time-range limits protect the system from dashboard queries over years of raw data.

**Ingest path.** Agents/collectors batch and push (or Prometheus-style pull scraping); write rates are high and steady, with backpressure and local buffering to survive network blips. Out-of-order and late points within a grace window must be accepted; clock skew on sources corrupts series alignment.

## Worked example (hypothetical)

Hypothetical: infrastructure metrics for 10,000 hosts, 100 metrics per host, scraped every 15 seconds. Series count = 1,000,000; ingest = 1M/15 ≈ 67,000 points/sec. Raw retention 15 days at ~2 bytes/point compressed: points = 67k x 86,400 x 15 ≈ 87 billion → ~174 GB plus index overhead — feasible but wasteful for old data. Tier it: raw 15s for 3 days (~35 GB), 1-minute rollups for 60 days (points per series per day drop from 5,760 to 1,440), 1-hour rollups for 2 years (24/day). Dashboards over 30 days read 1m rollups: 43,200 points/series instead of 172,800 raw — 4x fewer, and hourly views read 720 points. Cardinality guardrail: forbidding per-container-ID or per-request tags that would multiply series by 100x and break the maths entirely. Alerting evaluates on raw/recent data; SLO reports read rollups.

## Comparisons & trade-offs

| Store type | Ingest | Query strength | Retention/downsampling | Notes |
|---|---|---|---|---|
| Prometheus | Pull scrape, local TSDB | PromQL rates/windows | Recording rules, limited retention | Metrics/alerting standard |
| InfluxDB | Push, line protocol | Flux/SQL aggregations | Retention policies + tasks | General TSDB |
| TimescaleDB | Postgres inserts | Full SQL + time functions | Continuous aggregates, compression | Relational + time-series |
| ClickHouse | Batch inserts | Fast analytical scans | TTL + materialised rollups | Analytics-scale events |
| Plain Postgres | Row inserts | SQL, index scans | Manual partitioning | Small scale only |

## Failure modes & traps

- **Cardinality explosion** from high-cardinality tags (user_id, pod UID, URL) melting index/memory.
- **Averages of averages** in rollups producing wrong numbers; store sum+count.
- **Percentiles from rollups** without histograms — p99 cannot be reconstructed from averages.
- **Unbounded raw retention** turning storage cost into the outage.
- **Dashboard queries over raw years** scanning billions of points; enforce rollup usage and range limits.
- **Clock skew and late data** misaligning series and corrupting already-computed rollups.
- **Counter resets mishandled** in rate calculations after restarts.

## Interview follow-ups

**Q: Why do time-series stores compress so well?** A: Regular timestamps delta-encode to near zero and float values XOR-compress (Gorilla), reaching ~1–2 bytes/point, with columnar per-series layout.

**Q: What is cardinality and why fear it?** A: Distinct series count from tag combinations; high-cardinality tags explode index/memory and query cost — the main TSDB scaling limit.

**Q: How does downsampling work correctly?** A: Roll raw points into windowed sum/count/min/max (and histograms for percentiles) at coarser resolutions with longer retention; never average averages.

**Q: Retention design?** A: Tier by resolution: raw briefly for debugging/alerts, minute rollups for dashboards, hourly for long-term trends, dropping whole time partitions.

**Q: Metrics vs logs vs traces storage?** A: Metrics are numeric series for alerting/aggregation; high-cardinality detail belongs in logs/traces with different stores and sampling.

## Cheat sheet

- Append-heavy, time-partitioned, columnar; ~1–2 bytes/point compressed.
- Cardinality (tag combinations) is the scaling cliff — keep tags low-cardinality.
- Rollups store sum/count/min/max + histograms; tier retention by resolution.
- Rate() over counters, windows over gauges; guard dashboard query ranges.

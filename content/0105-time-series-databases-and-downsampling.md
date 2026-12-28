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

## Deep dive — derivations, edge cases and decision rules

### Mechanism: compression arithmetic and rollup algebra

Gorilla-style encoding exploits two regularities. Timestamps at a fixed scrape interval have constant first differences, so delta-of-delta is zero and encodes in a single control bit; jitter of a few seconds costs a handful of bits instead. Float values are XORed with the previous value: slowly changing gauges share exponent and high mantissa bits, so the XOR has long leading/trailing zero runs and only the meaningful middle bits are stored, often 10–20 bits per point. Rollups are only sound for aggregates forming a commutative monoid: sum, count, min and max combine associatively, so hourly rollups built from minute rollups equal rollups built from raw points. Averages do not combine without counts, and percentiles do not combine at all — hence histograms with fixed buckets, where bucket counts add exactly and quantile error is bounded by bucket width. Storage scales as $\text{series}\times\text{points/sec}\times\text{retention}\times\text{bytes/point}$, and every factor is a design lever.

$$
\bar{x}=\frac{\sum x_i}{n}\ \text{(store }\textstyle\sum x_i, n\text{)},\qquad S \approx C \cdot \frac{T}{\Delta}\cdot b,\quad b\approx 1\text{–}2\ \text{bytes/point}
$$

### Second worked example (hypothetical): smart-meter sensitivity

Hypothetical: 5 million smart meters report power draw every minute — 5 million series if meter ID is a tag, about $83{,}000$ points/sec. Raw retention of 90 days is $5\text{M}\times1{,}440\times90 \approx 648$ billion points; at 1.5 bytes/point that is roughly 970 GB compressed, feasible but the 5-million-series index is the real burden, and per-meter queries are rare (billing disputes). A tiered design keeps raw 14 days ($\approx 150$ GB), 15-minute rollups (sum/count/min/max) for 13 months, and hourly rollups for 5 years: rollup volume per series falls from 1,440 to 96 to 24 points/day, so the 13-month tier is about $5\text{M}\times96\times395\times1.5\text{B}\approx 284$ GB. Sensitivity: if meters move to 10-second reporting for grid balancing, ingest jumps $6\times$ to $500{,}000$ points/sec and raw 14 days alone approaches 900 GB, while the rollup tiers barely change — the correct response is shortening raw retention to 48 hours, not shrinking rollups, because billing and capacity questions never need 10-second data older than days. Conversely, tagging by tariff-plan-plus-region instead of meter ID for grid dashboards collapses series from 5 million to a few hundred, at the cost of losing per-meter drill-down in the metrics store (kept in the billing system instead).

### Edge cases and failure analysis

Late and out-of-order points arriving after a rollup window closes force either recomputation of that bucket or permanently wrong aggregates; define a lateness grace (for example 10 minutes) and route later data to a correction path. Counter resets and wrapping (32-bit counters overflow at 4.29 billion) corrupt naive rate calculations unless reset-aware functions are used. Cardinality spikes are often accidental: a deploy that adds `pod_name` or a version string with a build hash as a label can multiply series overnight and OOM the ingester before dashboards notice. Downsampling destroys spike visibility — a 30-second saturation event averaged into a 5-minute bucket may vanish — so alerting must run on raw or max-preserving rollups, not averages. Clock skew across sources makes cross-series alignment (ratio of two metrics) quietly wrong even when each series looks fine.

### Decision rules and thresholds

Budget cardinality explicitly: if projected series exceed roughly 1–10 million per node (engine-dependent), remove tags before adding hardware. Keep raw retention only as long as debugging/alerting needs — days, not months — and let rollups carry history; if raw storage exceeds about half the total, tiers are misbalanced. Store sum+count+min+max in every rollup and fixed-bucket histograms wherever p95/p99 will be asked later; never store bare averages or precomputed percentiles. Alert on raw or max rollups, dashboard on averages. Enforce a label allowlist in CI/review so new high-cardinality tags cannot ship silently.

### Sources

- [Prometheus documentation](https://prometheus.io/docs/introduction/overview/)
- [InfluxDB documentation](https://docs.influxdata.com/influxdb/)

## Cheat sheet

- Append-heavy, time-partitioned, columnar; ~1–2 bytes/point compressed.
- Cardinality (tag combinations) is the scaling cliff — keep tags low-cardinality.
- Rollups store sum/count/min/max + histograms; tier retention by resolution.
- Rate() over counters, windows over gauges; guard dashboard query ranges.

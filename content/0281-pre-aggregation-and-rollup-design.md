---
title: Pre-aggregation and rollup design
group: 14 · Data engineering for systems
order: 281
---
# Pre-aggregation and rollup design

> 14.2 Serving data & ML features · Priority P1

## Definition

Pre-aggregation computes and stores summary statistics — counts, sums, averages by dimension combinations — ahead of query time, so dashboards and APIs read small rollup tables instead of scanning raw events. Rollups are organised by granularity (minute/hour/day) and dimension sets (a data cube, or selected cuboids). The design trade is write-time compute and storage versus query latency, bounded by combinatorial explosion of dimension combinations and by which statistics can be rolled up at all.

## Intuition

Raw events are too many to scan per dashboard refresh; every possible aggregate is too many to store. Pre-aggregation is choosing which questions to answer in advance. The intuition mirrors caching: predict the hot query shapes (time × a few dimensions), materialise exactly those, and let rare ad-hoc queries pay full scan cost on raw data.

## Diagram

```
[Raw events] --> [Rollups: hour x dims] --> [Dashboard queries: ms]
        algebraic (sum/count) exact; quantiles/distinct via sketches
```

## How it works / Formal theory

Aggregates divide into **algebraic** (sum, count, min, max — roll up exactly from partials), **holistic** (median, percentiles, distinct count — cannot combine exactly; use sketches: HyperLogLog for distinct, t-digest/KLL for quantiles, with bounded error), and derived (average = sum/count, stored as both). Cube cardinality explodes multiplicatively:

```
cuboid rows ~= product of dimension cardinalities (capped by fact rows)
dims: day(365) x country(200) x device(5) x campaign(10k) -> 3.65B potential
  vs raw facts maybe 10B -> rollup barely smaller; choose cuboids by query log
rollup storage ~= sum over chosen cuboids; refresh cost ~= input rows scanned
```

Granularity ladder: minute rollups retained days, hourly for months, daily for years — queries pick the coarsest sufficient level. Incremental maintenance updates rollups from new partitions only; late data forces restatement of affected buckets, which is why rollups store mergeable partials (sum/count/sketches) rather than final ratios. Modern OLAP engines (ClickHouse materialised views, Druid rollup at ingestion) automate parts of this, but cuboid selection and retention remain design decisions. Query routing layer maps requests to the smallest covering rollup and falls back to raw when dimensions are missing.

## Worked example

Hypothetical: product analytics, 3B events/day raw (~1.5 TB/day columnar). Dashboard queries: DAU and event counts by day × country × platform, refreshed by thousands of users. Raw scan per query is untenable. Rollup design: hourly cuboid (hour × country(180) × platform(4) × event_type(60)) ≈ 24 × 180 × 4 × 60 ≈ 1.04M rows/day — trivially queryable; daily cuboid 43k rows/day retained 3 years. DAU needs distinct users: store HyperLogLog sketches per bucket (~1.5 KB each) instead of user lists; hourly sketches merge into daily with ~1% error, disclosed in UI as approximate. Hypothetical result: dashboard p95 from 40 s raw scans to 200 ms rollup reads; storage for a year of hourly rollups ≈ 380M rows, tens of GB. Ad-hoc funnel queries still hit raw/sampled data with honest latency expectations.

## Comparisons & trade-offs

| Approach | Query latency | Storage/write cost | Flexibility | Fits |
| --- | --- | --- | --- | --- |
| Raw scan only | Seconds–minutes | Minimal | Total | Ad-hoc, low QPS |
| Selected cuboids | Milliseconds | Moderate | Chosen shapes | Dashboards, known queries |
| Full cube | Milliseconds | Explosive | High | Few low-cardinality dims |
| OLAP engine on raw | Sub-second | Engine cost | High | Many query shapes, budget exists |
| Sampling | Fast | Low | Approximate everything | Exploration, huge volume |

## Failure modes & traps

- **Cube explosion**: adding one high-cardinality dimension (user_id, campaign) multiplies rows beyond raw size; rollups must exclude or sketch such dimensions.
- **Averaging averages**: storing mean without count makes correct re-aggregation impossible; store sum and count.
- **Exact distinct counts in rollups**: storing ID sets per bucket recreates raw volume; use HLL and label approximation.
- **Late data vs published rollups**: buckets mutate after dashboards showed them; restatement policy and provisional labelling apply.
- **Rollup staleness invisibility**: users cannot tell hourly rollup lag from real drop; surface data-as-of timestamps.
- **Dimension drift**: new country/platform values appear; rollup schemas and routing must absorb them without rebuilds.
- Pre-aggregating everything "just in case" — storage and refresh cost with no query benefit; drive cuboid choice from query logs.

## Interview follow-ups

**Q: Which statistics roll up exactly?** A: Sum, count, min, max, and sum/count pairs; median/percentiles/distinct need sketches (t-digest, HLL) with stated error, or raw scans.
**Q: How do you pick cuboids?** A: Mine query logs for dimension sets and frequency, estimate cuboid cardinality vs raw, materialise those with best latency-saved per storage-byte; review quarterly.
**Q: Rollup vs just buying an OLAP engine?** A: Engines scan columnar raw fast and flexibly; rollups still win on cost/latency for fixed dashboard shapes and huge volumes. Often both: engine over rollups plus raw fallback.
**Q: Handling late-arriving events in rollups?** A: Mergeable partials plus restatement of affected buckets within a window; beyond it, corrections or documented exclusion.
**Q: Retention design?** A: Fine granularity short retention, coarse long; align with query patterns and compliance deletion needs.

## Operational notes

Operationally, rollup freshness and correctness need the same monitoring as raw pipelines: compare rollup totals against raw control totals per partition, alert when a cuboid stops refreshing, and version rollup definitions so a changed dimension mapping does not silently rewrite history. When a new dimension becomes popular in query logs, backfilling its cuboid from retained raw data is possible only if raw retention covers the dashboard range — another reason retention policy and rollup design are decided together, not by separate teams.

## Deep dive — derivations, edge cases and decision rules

Cuboid size is not simply the product of dimension cardinalities; it is the number of occupied cells, which saturates at the fact-row count. If $N$ fact rows land roughly uniformly over $M$ possible cells, the expected occupied count is $M(1 - e^{-N/M})$: when $N \ll M$ almost every row occupies its own cell and the rollup saves nothing, and only when $N \gg M$ does the cuboid compress toward $M$ rows. Real dimension distributions are skewed, which helps — hot combinations absorb many rows — but skew also means the long tail of cells holds single rows, so storage is dominated by rare combinations that queries rarely touch. The design quantity is therefore the compression ratio $N / \text{occupied}$, and a cuboid whose ratio is near one is raw data wearing a rollup costume.

$$
\text{occupied cells} \approx M\left(1 - e^{-N/M}\right), \qquad \text{compression} = \frac{N}{\text{occupied}}, \qquad M = \prod_i d_i
$$

Sketch-based measures add a second calculus. HyperLogLog relative error is about $1.04/\sqrt{m}$ for $m$ registers, independent of cardinality, and sketches merge exactly only when register count, hash function, and seed match across every partial. Quantile sketches such as t-digest have error concentrated in the tails by design, which suits p95 latency but makes median estimates from merged digests less trustworthy than users assume.

**Second example (hypothetical).** A retail chain records 900 million line items per day and considers an hourly cuboid over hour (24) × store (4,000) × category (120) × channel (3), giving $M = 34.56$ million possible cells. With $N = 900$ million, $N/M \approx 26$, so occupancy saturates near $M$: about 34.6 million rows per day, a compression ratio near 26 — worthwhile. Dropping store to region (40) gives $M = 345{,}600$ cells and compression above 2,600, at the cost of losing store-level drill-down. Sensitivity check: doubling stores to 8,000 doubles $M$ to about 69 million rows daily while query value barely changes, because most added cells are sparse; halving fact volume to 450 million leaves occupancy still near saturation, so rollup size barely shrinks — rollup cost is set by dimension cardinality once $N \gg M$, not by traffic. Adding one high-cardinality dimension such as SKU (200,000 values) explodes $M$ by five orders of magnitude and occupancy collapses to nearly $N$, which is the quantitative signature of a dimension that belongs in raw scans or sketches, not cuboids.

Edge cases beyond cube explosion: slowly changing dimensions, where a store moves region mid-month and restating history under the new mapping rewrites published rollups unless dimension versions are pinned; deletions and corrections against min/max aggregates, which are not invertible, so a retracted extreme value forces bucket recompute from raw; unknown or null dimension values forming a giant catch-all bucket that hides data-quality failures inside a legitimate-looking cell; sketch merges across pipelines built with different hash seeds, producing silently wrong distinct counts; daylight-saving days where hourly buckets number 23 or 25, breaking naive daily rollups that assume 24; and ratio metrics whose denominator bucket is zero or tiny, yielding infinities or wild percentages that dashboards render as real spikes.

Decision rules: if $N/M$ is below about 3 for a proposed cuboid, then do not materialise it, because occupancy maths says compression is too weak to pay refresh cost. If a dimension's cardinality grows with the business (stores, campaigns, SKUs), then budget cuboid growth at that rate or exclude the dimension, because rollup size will track cardinality, not traffic. If distinct counts must reconcile exactly with finance, then keep exact sets for that measure or scan raw, because sketch error, however small, will not tie out. If late corrections include deletions, then store mergeable partials plus a raw recompute path for affected buckets, because non-invertible aggregates cannot be patched. If query logs show a cuboid untouched for a quarter, then drop it, because refresh cost without reads is pure waste.

### Sources

- [ClickHouse documentation — materialized views and aggregation](https://clickhouse.com/docs/en/materialized-view)
- [Apache Druid documentation — rollup at ingestion](https://druid.apache.org/docs/latest/ingestion/rollup/)

## Cheat sheet

- Precompute hot query shapes; route queries to smallest covering cuboid, raw as fallback.
- Algebraic aggregates roll up exactly; distinct/quantiles need HLL/t-digest sketches.
- Store sum+count, never bare averages; partials must be mergeable for late data.
- Cardinality maths before materialising: product of dimension sizes vs fact rows.
- Granularity ladder: minute/days, hour/months, day/years retention.
- Label approximate and provisional numbers; show data-as-of time.

---
title: Metrics cardinality and label discipline
group: 12 · Observability
order: 240
---
# Metrics cardinality and label discipline

## Definition
Metrics cardinality is the number of unique time series a metric creates, determined by the combination of label values: a metric with labels `endpoint` (50 values) × `status` (5) × `region` (4) has up to 1,000 series. Label discipline is keeping that product bounded by putting only low-cardinality, operationally meaningful dimensions in labels, and high-cardinality identifiers (user ID, request ID, order ID) in logs and traces instead. Cardinality is the primary cost and stability driver for time-series databases like Prometheus: every series costs memory, index space, and query time whether or not anyone looks at it.

## Intuition
Labels feel free when you add them and expensive forever after. One engineer adding `user_id` to a request counter turns 1,000 series into 10 million, and the metrics system — the thing you need most during an incident — falls over or sends a shocking bill. The intuition: metrics aggregate, so their dimensions must be things you aggregate by; anything you would look up individually belongs in logs/traces.

## Diagram

```
[Metric + labels] --> [Series = product of label values]
   user_id as label -> cardinality explosion -> cost / OOM
   keep labels bounded: endpoint template, status, region
```

## How it works / Formal theory
**The maths.** Series count multiplies across labels:

```
series ≈ |label1| × |label2| × ... × |labelN|   (active combinations)
```

Memory per series in Prometheus is roughly 1–3 KB of head-block overhead plus samples (compressed to ~1–2 bytes/sample with XOR encoding at typical scrape intervals). Hypothetical: 5 million active series → several GB of RAM just for series metadata, slower queries, longer compaction, and cardinality explosions are a leading cause of Prometheus OOM. Managed metrics services often price per active series or per ingested sample, so cardinality is literally the bill.

**Good labels:** service, endpoint template, method, status class/code, region/AZ, instance/pod (bounded by fleet size), tenant tier (not tenant ID, unless tenant count is small and bounded), error type from a fixed enum. **Bad labels:** user/account/order/request IDs, raw URLs, email, IP address, full error messages, timestamps, git SHA on every metric (use an info metric), feature-flag combinations without bound. Rule of thumb: if the value set grows with users or time, it is not a label.

**Techniques.** Recording rules pre-aggregate high-cardinality raw metrics into low-cardinality rollups for dashboards/alerts, with shorter raw retention. Relabeling drops noisy labels at scrape/ingest. Metric relabeling and `drop` rules in remote-write protect central storage from edge explosions. Histogram buckets multiply series too: 12 buckets × label combinations, plus sum/count — budget for it; native histograms (Prometheus) reduce this. Exemplars attach trace IDs to histogram points, giving per-request lookup without per-request series. Cardinality budgets per team/service with alerts on series growth rate catch explosions in CI or staging before production: test that a change does not multiply active series.

**When high cardinality is genuinely needed** — per-tenant metrics for 50 enterprise tenants is fine; per-tenant for 500,000 tenants belongs in a system designed for it (columnar analytics over events, or logs with aggregation), not a TSDB. Wide-event/observability platforms invert the model (store events, aggregate at query) at different cost trade-offs.

## Worked example
Hypothetical: `http_requests_total{service, endpoint, method, status}` with 30 services × 40 endpoints × 4 methods × 6 statuses ≈ 28,800 series worst case, ~8,000 active — healthy. A developer adds `customer_id` 'temporarily for debugging' with 200,000 active customers: series jump toward millions within hours, Prometheus memory climbs from 6 GB to OOM, dashboards time out during the very incident being debugged. Fix: drop the label via relabeling immediately, move customer-level debugging to structured logs and trace attributes, add a CI check failing builds that introduce labels from a denylist (id-like names) or increase staging series count by >20%, and alert on `prometheus_tsdb_head_series` growth rate. Post-incident, a per-service cardinality budget (e.g. 50,000 active series) with a dashboard makes the cost visible to owners.

## Comparisons & trade-offs
| Dimension | In labels? | Why | Put it instead |
|---|---|---|---|
| Endpoint template, method, status | Yes | Bounded, aggregated constantly | — |
| Region, AZ, instance | Yes | Bounded by topology | — |
| Tenant tier / plan | Yes | Small enum | — |
| Tenant ID (500k tenants) | No | Unbounded growth | Logs, traces, analytics events |
| User/request/order ID | No | One series per entity | Logs/traces with exemplars |
| Raw URL, error message | No | Unbounded strings | Route template; error-type enum |
| Version/SHA | Info metric only | Multiplies every series | `build_info` gauge joined at query |

## Failure modes & traps
- **ID labels** (user, request, session) — the canonical cardinality explosion.
- **Raw paths instead of route templates**: `/users/123`, `/users/124`, … each a series.
- **Labels added 'temporarily'** and never removed; series persist until retention expires.
- **Histogram bucket sprawl**: 20 buckets × many label combos; choose buckets around SLO thresholds.
- **Per-pod labels in long-retention storage** after pods churn — use recording rules to roll up before remote-write.
- **No cardinality alerting**, so explosions are discovered by OOM or invoice.

## Interview follow-ups
**Q: Why not just buy a bigger Prometheus?** A: Cardinality growth is multiplicative and unbounded with ID labels; hardware chases an exponential. Bounded labels plus recording rules keep series proportional to system structure, not user count.

**Q: How do you debug one customer's issue without a customer label?** A: Logs and traces filtered by customer ID, exemplars from metric histograms to example traces, and tenant-tier labels for aggregate patterns. Metrics find that something is wrong; events find for whom.

**Q: What is a recording rule for?** A: Precomputing expensive or high-cardinality aggregations into new low-cardinality series on a schedule, so dashboards/alerts query cheap rollups and raw data can have shorter retention.

**Q: Are histogram buckets a cardinality problem?** A: Yes — each bucket is a series. Twelve buckets across 1,000 label combos is 12,000 series plus sum/count. Choose few buckets near SLO thresholds or use native histograms.

**Q: Per-tenant SLOs for 100k tenants — how?** A: Not TSDB labels. Compute from event/log pipelines into a columnar store, or maintain counters in a purpose-built aggregation service; reserve TSDB labels for bounded dimensions.

## Cheat sheet
- Series = product of label value counts; memory/cost scale with active series.
- Labels: bounded enums you aggregate by. IDs/raw URLs/messages → logs & traces.
- Recording rules roll up; relabeling drops; exemplars link histogram → trace.
- Budget cardinality per service; alert on series growth; CI-check new labels.
- Histogram buckets multiply series — few buckets near SLO thresholds, or native histograms.

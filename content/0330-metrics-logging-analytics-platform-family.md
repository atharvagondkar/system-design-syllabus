---
title: Metrics / logging / analytics platform family
group: 16 · Case playbooks & pattern recognition
order: 330
---
# Metrics / logging / analytics platform family

## Prompt, objective, constraints
Design a metrics/logging/analytics platform: services emit metrics, logs, and traces; teams query dashboards and alerts in near real time and analyse history. Objective: high-throughput ingestion, time-series storage with rollups, cardinality control, query performance, and cost management. Constraints: ingest is write-dominated and bursty during incidents (exactly when data matters most); cardinality explosions are the classic outage; retention is tiered by resolution.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| producers          |     | stream ingest +    |     | columnar store /   |
| (logs/metrics)     | --> | buffer             | --> | OLAP               |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- alerts + dashboards ----+
```

## Clarifying questions
Ingest volume: events/points per second, log GB/day? Cardinality: series count, label dimensions? Query patterns: dashboards, alerting, ad-hoc investigation? Freshness: alerting latency? Retention per resolution? Multi-tenancy and isolation? Sampling acceptable for traces/logs?

## Structure
Agents/collectors on hosts → ingestion gateway (auth, rate limit, schema validation) → stream buffer (Kafka) → stream processors (aggregation, rollups, alert evaluation) → hot time-series store + columnar/object storage for logs and long retention → query layer with caching → dashboards/alerts. Supporting: schema/cardinality governance, downsampling jobs, cost attribution per team.

## Quantified model solution
Hypothetical: 50k hosts/services emitting 200 series each every 15 s → 50k × 200 / 15 ≈ 667k points/s. At ~2-4 bytes/point compressed in a TSDB (delta-of-delta timestamps, XOR float compression as in Gorilla-style encoding), ingest storage ≈ 2-5 GB/day for raw points before replication — small; the real costs are index/cardinality memory and query fan-out. Logs are the volume: 10 TB/day raw logs compressed ~10:1 in columnar/object storage; hot searchable window 7 days, archive 13 months at cold prices. Traces sampled head-based 1-5% plus tail-based retention of errors/slow traces.

Rollups: 15 s raw for 2 days, 1 min for 30 days, 5 min/1 h for 13 months — each tier ~10-60× smaller. Alerting evaluates on the stream or hot store with sub-minute latency; alert rules are queries with thresholds, for-duration, and routing (paging vs ticket). Cardinality control: label allowlists, per-tenant series quotas, dropping high-cardinality labels (user IDs, request IDs belong in logs/traces, not metric labels); a series-count circuit breaker per tenant protects the platform during a bad deploy. Query layer: fan-out to shards by series hash, merge, cache dashboard queries (30-60 s TTL), and cap query cost (time range × series) with timeouts so one ad-hoc query cannot starve alerting.

Ingestion backpressure: Kafka buffer absorbs incident bursts; load shedding drops debug logs before metrics, sampled traces before errors — priority classes defined in advance.

Schema governance for logs and events mirrors metric cardinality discipline: versioned event schemas, required fields for service and trace correlation, and rejection or quarantine of malformed payloads at ingestion keep downstream queries trustworthy instead of forcing every dashboard author to defensively parse free text.

## Comparisons & trade-offs
| Choice | Wins when | Loses when |
|---|---|---|
| Push ingestion (agents) | short-lived jobs, control | agent management, backpressure |
| Pull scraping (Prometheus-style) | service discovery, simplicity | ephemeral/short tasks |
| TSDB (hot) + object (cold) | cost/performance balance | query complexity across tiers |
| Logs in search index | full-text investigation | cost at TB/day scale |
| Logs in columnar/object + scan | cheap retention | slower ad-hoc queries |
| Head sampling traces | simple, predictable cost | misses rare errors |
| Tail sampling | keeps interesting traces | buffering cost/complexity |
| Precomputed rollups | dashboard latency | flexibility, storage of tiers |

## Scaling and cloud mapping
Partition ingestion and storage by tenant/series hash; stream processing for rollups and alerts. AWS: Kinesis/MSK, Managed Prometheus/Grafana or self-hosted, OpenSearch for hot logs, S3 + Athena for archive. GCP: Pub/Sub, Managed Service for Prometheus, BigQuery for analytics, Cloud Logging. Azure: Event Hubs, Azure Monitor/Prometheus, Log Analytics, Data Explorer. Multi-region: ingest regionally, replicate aggregates/alerts globally; raw data stays regional for cost and compliance.

## Failure modes & traps
Cardinality explosion from a label with unbounded values (user ID) taking down the TSDB. Alerting depending on the same overloaded pipeline it monitors — independent minimal health path. Incident log storms filling disks and dropping the evidence. Dashboard queries scanning raw retention because rollups were skipped. Clock skew corrupting time-series ordering. No per-tenant quotas: one team's debug logging starves everyone's alerting. Retention "forever" on hot storage.

## Interview follow-ups
**Q: Cardinality suddenly 100×?** A: Per-tenant quotas and circuit breakers, top-offender reporting, drop/relabel rules deployed without restart.
**Q: Alert latency under a minute?** A: Stream evaluation or hot-store queries on raw resolution; for-duration trades speed vs flapping.
**Q: Logs vs metrics vs traces — which for what?** A: Metrics for alerting/trends (cheap, aggregated), logs for discrete events, traces for request causality; link by IDs.
**Q: Cost cut 40%?** A: Sampling, rollup tiers, cold archive, cardinality governance, log level discipline — measured by tenant attribution.
**Q: Query p99 during incident?** A: Cache dashboards, cap ad-hoc query cost, isolate alerting capacity from exploration.

## Rubric & closing
Strong answers compute points/s and log volume separately, govern cardinality, tier retention with rollups, and protect alerting capacity. Closing: "Collectors push metrics, logs, and sampled traces through a buffered ingestion tier into stream processors that roll up, alert, and write hot time-series plus columnar archives. Cardinality quotas and priority shedding keep incidents from drowning the platform, queries are cost-capped and cached, and retention tiers match resolution to age. Cost is attributed per tenant so volume decisions stay honest."

## Deep dive — derivations, edge cases and decision rules

Sampling error must be derived before a sampled signal drives an alert. If errors occur with true rate $p$ and $n$ independent events are sampled, the standard error of the estimated rate is

$$\sigma_{\hat p}=\sqrt{\frac{p(1-p)}{n}}$$

Relative error is brutal for rare events: estimating a $0.1\%$ error rate from $10{,}000$ samples gives $\sigma\approx0.032$ percentage points, about $32\%$ relative error. Tail latency is worse because the $99$th percentile depends on the sparsest part of the distribution. Metrics that count every request cheaply should therefore carry alerting, while sampled traces explain causes. Rollups introduce a second approximation: averaging per-instance percentiles is mathematically wrong, whereas mergeable histograms preserve enough distribution to compute quantiles after aggregation.

Consider a retail platform with $4{,}500$ stores sending point-of-sale telemetry. Each store emits $120$ metric series every $30$ seconds, giving $18{,}000$ points per second, modest for ingestion. The risk is label design: adding store ID is bounded at $4{,}500$ values, but adding terminal ID multiplies series by about $12$, and adding a promotion code with $30{,}000$ historical values can explode cardinality if old series are not expired. Query cost shows the same multiplication. A dashboard asking for p95 checkout latency by region over $24$ hours reads $2880$ raw points per series at $30$-second resolution; with $54{,}000$ terminal series that is about $156$ million points before filtering. A $5$-minute rollup cuts that to roughly $15.6$ million, and pre-aggregating by region cuts it far more. Sensitivity is driven by retention at raw resolution: extending raw storage from two days to thirty multiplies scan and storage fifteen-fold, while barely improving month-old incident analysis.

Edge cases include stores reconnecting after an outage and backfilling hours of points with old timestamps, creating late-data storms. Clock drift can place sales in the wrong promotion window. A deploy that renames a label silently splits every dashboard and alert. Cardinality quotas that drop new series may hide exactly the failing store that just came online. Log sampling based on hash of request ID is stable, but sampling based on arrival order biases against bursts. Alert evaluation on rolled-up data can miss a two-minute outage that raw data would catch.

Tie fidelity to the decision being made. If an alert protects revenue or safety, then base it on unsampled counters or histograms with known error. If a label's value count grows with users, orders, or devices, then keep it in logs or traces rather than metric labels. If dashboards scan more points than a set budget, then require rollups or pre-aggregation instead of larger query nodes. If late data can rewrite history, then define a lateness horizon and mark revised aggregates. If a schema change renames a signal, then dual-emit during migration and test alerts against both names.

Cost attribution turns cardinality governance from policing into engineering feedback. Charge each team for active series, ingested log bytes, retained storage, and query scan volume, then show the top labels and services driving change. In the retail example, moving from store-level to terminal-level series multiplies active series by about twelve; if a team needs terminal diagnosis only during incidents, sampled or on-demand collection can provide it without permanent cardinality. Sensitivity to retention is similar: keeping raw $30$-second data for thirty days instead of two increases that tier fifteen-fold, while five-minute rollups answer most historical questions. Publish a budget per service with alerts at forecast breach, not after invoice arrival. When a quota drops data, emit a visible dropped-series metric and notify the owning team, because silent loss during an incident is worse than an explicit trade-off made in advance. Review the largest series and log producers weekly with their owners, since small label changes compound quietly across thousands of stores and services.

### Sources
- [Prometheus data model](https://prometheus.io/docs/concepts/data_model/)
- [OpenTelemetry signals](https://opentelemetry.io/docs/concepts/signals/)

## Cheat sheet
- Points/s = hosts × series / interval; logs dominate bytes, cardinality dominates risk.
- Rollups: raw days, 1-min weeks, hourly months — 10-60× per tier.
- No unbounded label values; per-tenant series quotas and breakers.
- Priority shedding: debug logs first, metrics/errors last.
- Alerting capacity isolated from ad-hoc query load.

## Primary sources


- AWS Documentation, Choosing an AWS compute service (EC2, Lambda, ECS/EKS, Fargate, Batch): https://docs.aws.amazon.com/decision-guides/latest/decision-guides/choosing-aws-compute-service.html?tag=sekin0c-20
- Google Cloud Documentation, Select a managed container runtime environment (Cloud Run incl. functions, GKE Autopilot): https://cloud.google.com/architecture/select-managed-container-runtime-environment
- Microsoft Learn, Comparing AKS with other Azure container options (AKS Automatic, Container Apps, Functions): https://learn.microsoft.com/en-us/azure/aks/compare-container-options-with-aks
- Google Cloud Documentation, Gemini Enterprise Agent Platform name changes (Vertex AI -> Agent Platform, Agent Engine -> Agent Runtime, Vertex AI Search -> Agent Search, Vector Search 2.0 -> Agent Retrieval): https://cloud.google.com/gemini-enterprise-agent-platform/vertex-ai-name-changes
- Microsoft Learn, What is Foundry IQ? (Azure AI Search is now Foundry IQ; agentic retrieval): https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/what-is-foundry-iq

---
title: Observability per cloud + OpenTelemetry: CloudWatch/X-Ray vs Cloud Monitoring/Trace vs Azure Monitor/App Insights
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 455
---
# Observability per cloud + OpenTelemetry: CloudWatch/X-Ray vs Cloud Monitoring/Trace vs Azure Monitor/App Insights

> 18.5 Reliability, DR, compliance & FinOps · Priority P1

## Definition

Observability per cloud combines metrics, logs and traces — CloudWatch + X-Ray, Cloud Monitoring/Logging/Trace, Azure Monitor + Application Insights — increasingly unified by OpenTelemetry instrumentation that keeps telemetry portable while backends remain cloud-native or third-party.

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           |       CloudWatch/X-Ray vs Cloud        |
           | Monitoring/Trace vs Azure Monitor/App  |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

Monitoring asks known questions (is CPU high?); observability answers unknown ones (why are checkout errors spiking for one tenant in one AZ?). The design goal is high-cardinality, correlated telemetry — trace IDs joining logs, metrics and exemplars — at a cost that does not punish the teams who instrument well.

## How it works

Instrumentation standard: OpenTelemetry SDKs/collectors emit traces, metrics and logs in OTLP; collector pipelines process (batch, sample, redact, route) to backends. This decouples code from vendor agents — ADOT (AWS), Google Cloud Ops agents/OTel, Azure Monitor OpenTelemetry distro — and lets platform teams change backends without re-instrumenting services.

Per-cloud backends:
- **AWS**: CloudWatch Metrics/Logs (Logs Insights queries), X-Ray traces (or CloudWatch Application Signals), Container Insights, Synthetics canaries, RUM; metric streams to third parties.
- **GCP**: Cloud Monitoring (PromQL-compatible), Cloud Logging with log-based metrics, Cloud Trace, Error Reporting, SLO monitoring built in; Managed Service for Prometheus for Kubernetes metrics.
- **Azure**: Azure Monitor metrics/logs (KQL), Application Insights (traces, dependencies, live metrics), Log Analytics workspaces, Azure Managed Grafana; diagnostic settings route resource logs centrally.

Signal design: RED metrics per service (rate, errors, duration), USE for resources (utilisation, saturation, errors), structured logs with trace/span IDs and tenant context, head-based sampling for traces with tail-based retention of errors/slow traces in the collector. SLOs with error budgets and burn-rate alerts replace threshold soup; alerts page on user impact, ticket on capacity trends.

Cost engineering: log volume is the usual bill shock — log levels in production, sampling of high-volume info logs, metric cardinality discipline (no user IDs as metric labels), retention tiers (hot days, archive to object storage), and per-team showback. Cardinality explosions in Prometheus-style systems are an availability risk, not just cost.

```
alert_quality = actionable_pages / total_pages   (target high; every page needs a runbook)
telemetry_cost ≈ log_GB_ingested + metric_series + trace_spans_retained   (budget per service)
```

Platform ownership keeps telemetry coherent: the platform team owns collector pipelines, sampling policy, dashboard templates and cost guardrails; service teams own instrumentation quality and alert runbooks. New services inherit dashboards and alerts from the golden path, so observability is present at first deploy rather than added after the first incident. Review alert quality monthly — pages with no action get fixed or deleted, missing signals from incident reviews become instrumentation tickets. The system is healthy when an on-call engineer can answer what changed, who is affected and where it hurts within minutes, from one trace or dashboard link in the alert.

## Worked example

Hypothetical: 80 microservices on EKS/GKE/AKS mix, incident MTTR dominated by "which service, which deploy". Programme: OTel auto-instrumentation plus manual spans on business operations, collector per cluster with tail sampling (keep errors + p95 traces, 5% baseline), logs structured JSON with trace IDs, RED dashboards generated per service from catalogue metadata, SLO burn alerts paging owning teams. Log ingestion drops 40% after removing debug payloads and sampling health-check logs; MTTR falls because one trace ID joins edge to database. AI services add token/cost/latency metrics and prompt/response sampling with redaction into the same pipeline.

Exemplars linking metric spikes to example traces shorten diagnosis further, connecting aggregate symptoms to individual request evidence without searching blindly.

## Comparisons & trade-offs

| Dimension | AWS | GCP | Azure |
|---|---|---|---|
| Metrics/logs | CloudWatch | Cloud Monitoring/Logging | Azure Monitor/Log Analytics |
| Tracing | X-Ray, Application Signals | Cloud Trace | Application Insights |
| Query language | Logs Insights, Metrics Insights | PromQL, MQL, LogQL-style | KQL |
| K8s metrics | Container Insights, AMP | Managed Prometheus | Container Insights, Managed Prometheus |
| OTel path | ADOT collector | OTel collector/exporters | Azure Monitor OTel distro |

## Failure modes & traps

Unstructured logs without correlation IDs; metric labels with unbounded cardinality; alerts on causes (CPU) instead of symptoms (error budget burn); sampling that discards error traces; PII/secrets in logs and traces; dashboards per engineer instead of per service; telemetry pipeline as single point of failure with no buffering; retention so short that last week's incident is uninvestigable.

## Interview follow-ups

**Q: OpenTelemetry or vendor agents?** A: OTel instrumentation and collector pipeline; backend choice stays reversible and multi-cloud consistent.

**Q: Sampling strategy?** A: Head-based baseline plus tail-based keep for errors/slow/rare routes; always keep deploy markers and SLO-relevant signals unsampled.

**Q: Log cost control?** A: Levels, sampling, field discipline, retention tiers, per-team budgets and alerts on ingestion anomalies.

**Q: SLO alerting design?** A: Multi-window burn-rate alerts tied to error budgets; page on fast burn, ticket on slow burn; runbooks linked in alerts.

**Q: Observability for AI features?** A: Token, latency, cost, quality-score and guardrail metrics as first-class signals, joined by trace ID to infra telemetry.

## Deep dive — derivations, edge cases and decision rules

### Cardinality multiplies, sampling divides

Metric storage scales with the number of distinct label combinations. For labels with cardinalities $c_1, c_2, \dots, c_k$, worst-case active series are

$$S = \prod_{i=1}^{k} c_i$$

so adding a tenant label with $2{,}000$ values to a metric already split by service ($80$), status ($5$) and region ($4$) jumps from $1{,}600$ series to a potential $3.2$ million — the multiplication, not any single label, is the hazard. Trace cost obeys the opposite lever: retained spans per second equal request rate $\times$ spans per trace $\times$ keep probability. Tail sampling changes the effective keep probability for interesting traces to near $1$ while holding the baseline low, but the collector must buffer complete traces for the decision window, so memory sizing is $\text{rate} \times \text{span size} \times \text{window}$; undersized buffers silently drop exactly the long, error-heavy traces the policy exists to keep. Log cost is simpler and crueller: bytes per request times request rate times retention days, with JSON field bloat acting as a hidden multiplier on every term.

### Second example: a checkout platform's telemetry bill

Hypothetical: an e-commerce platform serves $9{,}000$ requests per second at peak, averaging $4{,}000$. Each request emits $6$ log lines averaging $700$ bytes structured JSON: $4{,}000 \times 6 \times 700 \approx 16.8$ MB/s, about $1.45$ TB per day ingested. At a blended USD 0.35 per GB ingested and indexed, that is roughly USD 508 per day, USD 15k per month, before retention. Traces average $22$ spans of $1.2$ KB; full retention would be $4{,}000 \times 22 \times 1.2\text{ KB} \approx 105$ MB/s, clearly untenable, while $4\%$ head sampling plus tail-keep of errors ($0.6\%$ of requests) retains about $4.6\%$, near $4.9$ MB/s. Sensitivity: if a deploy adds request/response payload logging and line size doubles to $1.4$ KB, log cost doubles to USD 30k monthly with zero diagnostic gain; if health-check and load-balancer logs (here $38\%$ of lines) are sampled at $1\%$, ingestion falls to about $0.92$ TB per day and saves roughly USD 5.6k monthly. The collector buffer for a $30$-second tail window at peak needs $9{,}000 \times 22 \times 1.2\text{ KB} \times 30 \approx 7.1$ GB per collector shard — a number that must be provisioned, not discovered.

### Edge cases in the pipeline itself

Sampling decisions made per-service rather than per-trace fragment traces into useless partials. Clock skew across hosts makes span waterfalls lie about causality. Redaction applied in the backend instead of the collector means secrets already crossed the network and entered storage. Alert rules on sampled metrics undercount rare errors precisely when traffic is low. Retention tiers that delete logs at $14$ days while incident reviews run at $30$ days guarantee missing evidence. A single collector deployment for all clusters turns a telemetry outage into total blindness during the incident that caused it. Exemplar links from metrics to traces are cheap to keep and disproportionately valuable, because they connect an aggregate spike to one concrete request without a separate search. Deploy markers belong in the same unsampled category, since half of all incident timelines begin with a release.

### Decision rules

- If a proposed label has cardinality above $100$ or is user-derived, then put it in logs/traces as an attribute, never as a metric label.
- If log ingestion per service exceeds $5\%$ of that service's compute spend, then require sampling, level or field reduction within one sprint.
- If tail-sampling buffer memory cannot hold peak rate for the full decision window, then shard collectors before enabling the policy.
- If an alert pages without a linked runbook and dashboard, then delete or downgrade it at the next monthly review.
- If retention is shorter than the incident-review cycle plus $14$ days, then extend archive retention even if hot retention stays short.

### Sources

- [AWS Distro for OpenTelemetry introduction](https://aws-otel.github.io/docs/introduction)
- [Microsoft Azure Monitor OpenTelemetry enablement](https://learn.microsoft.com/en-us/azure/azure-monitor/app/opentelemetry-enable)

## Cheat sheet

- OpenTelemetry everywhere; backends CloudWatch/X-Ray, Monitoring/Trace, Azure Monitor/App Insights.
- RED for services, USE for resources, structured logs with trace IDs.
- Tail sampling keeps errors; cardinality discipline keeps costs sane.
- SLO burn-rate alerts over threshold soup; every page has a runbook.
- Budget telemetry per service; showback drives hygiene.

## Primary sources


- AWS Documentation, Well-Architected Framework pillars (six pillars): https://docs.aws.amazon.com/wellarchitected/latest/framework/workloads.html
- AWS Documentation, What Is AWS Control Tower? (landing zone, controls, Account Factory): https://docs.aws.amazon.com/controltower/latest/userguide/what-is-control-tower.html
- Google Cloud Documentation, Landing zone design in Google Cloud: https://cloud.google.com/architecture/landing-zones

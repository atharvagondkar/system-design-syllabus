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

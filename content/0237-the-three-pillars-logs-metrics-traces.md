---
title: The three pillars: logs, metrics, traces
group: 12 · Observability
order: 237
---
# The three pillars: logs, metrics, traces

## Definition
The three pillars of observability are logs (discrete, timestamped event records), metrics (numeric measurements aggregated over time, typically as time series), and traces (the causal path of one request across services, as a tree of timed spans). Together they answer what happened, how much/how often, and where time went. Modern practice adds profiles and events, and OpenTelemetry standardises collection, but the pillar distinction remains the basic vocabulary for choosing the right signal: metrics for alerting and trends, traces for per-request latency anatomy, logs for detailed context on specific events.

## Intuition
Metrics are the vital-signs monitor: cheap, continuous, tells you the patient is deteriorating but not why. Traces are the CT scan of one episode: exactly which organ (service/span) consumed the time. Logs are the clinician's notes: rich, specific, expensive to store at full fidelity. Systems fail in production in ways dashboards alone cannot explain; observability is designing the signals so an engineer can ask new questions of a running system without shipping new code.

## Diagram

```
Logs:   [Events: what happened] ----+
Metrics:[Numbers over time] -------+--> [Dashboards / alerts / debug]
Traces: [One request across services]-+
```

## How it works / Formal theory
**Metrics.** Counters (monotonic: requests, errors), gauges (current value: queue depth, connections), histograms (latency distributions — bucketed so percentiles can be computed and aggregated across instances). Stored as time series identified by metric name plus label set; cardinality (unique label combinations) drives cost. Metrics are pre-aggregated and lossy by design: you cannot recover the one slow request from a histogram, but you can alert on p99 burn rate for a year of data cheaply. RED/USE and golden signals are metric-selection frameworks.

**Logs.** Structured (JSON) events with consistent fields: timestamp, severity, service, message, trace_id, tenant/request IDs. Unstructured text logs resist querying; structured logs support filtering and aggregation but at high volume cost more than metrics per insight. Log levels and sampling control volume; error logs should carry enough context to act without reproducing the request. Logs answer 'what exactly did this component see/decide?' including business events metrics cannot express.

**Traces.** A trace is one end-to-end operation; spans are timed units of work (HTTP handler, DB query, RPC) with parent-child relationships, propagated via context headers (W3C traceparent). Traces expose fan-out, serial-vs-parallel structure, retry storms, and the long-tail span dominating p99. Sampling (head-based probability or tail-based keep-errors/slow) controls cost; exemplars link a metric data point to a representative trace ID, bridging pillars.

**Correlation is the point.** Shared keys — trace_id in logs, exemplars in metrics, service/tenant labels everywhere — let an investigator pivot: alert fires on error-rate metric → exemplar trace shows failing span → logs filtered by trace_id show the exception and inputs. Without correlation IDs, three pillars are three silos. OpenTelemetry provides vendor-neutral APIs/SDKs and the OTLP protocol for all three signals; backends (Prometheus/Mimir, Loki/Elasticsearch, Jaeger/Tempo, or commercial APMs) store and query them.

**Cost shape.** Metrics cost scales with cardinality × retention; logs with bytes ingested × retention; traces with spans sampled × span size. A service emitting 10,000 log lines/s at 500 bytes is 432 GB/day before replication — sampling, level discipline, and tiered retention (hot days, cold months) are architectural decisions, not afterthoughts.

## Worked example
Hypothetical: checkout p99 latency jumps from 400 ms to 2.5 s at 14:03. Metric alert fires on burn rate within 5 minutes; dashboard shows error rate flat, latency up, saturation normal — so it is slowness, not failure. Exemplar traces from the latency histogram show one span, `fraud-check RPC`, taking 2.1 s of the 2.5 s, with three retry child spans. Logs filtered by that trace_id reveal connection-pool wait messages and a downstream deploy at 14:01. Root cause: the fraud service's new version halved its thread pool; retries amplified load. Time to diagnosis with correlated signals: ~15 minutes. Without traces, the team would be reading five services' logs guessing; without metrics, nobody would have been paged; without logs, the pool-wait detail would be invisible. Each pillar covered the others' blind spot.

## Comparisons & trade-offs
| Signal | Unit | Strength | Weakness | Cost driver | Primary use |
|---|---|---|---|---|---|
| Metrics | Time series points | Cheap, alertable, long retention | Pre-aggregated; no per-request detail | Cardinality × retention | SLOs, alerting, capacity |
| Logs | Event records | Rich context, business detail | Volume cost, query speed at scale | Bytes ingested × retention | Debugging, audit-adjacent detail |
| Traces | Spans in a request tree | Latency anatomy, dependency map | Sampling may miss the incident | Spans sampled × size | Distributed latency, fan-out |
| Profiles | Stack samples | CPU/memory hotspots in prod | Tooling maturity | Sampling rate | Performance optimisation |

## Failure modes & traps
- **Logging everything at INFO** with payloads: cost explosion, PII leakage, and the signal drowned in noise.
- **Metrics with unbounded labels** (user_id, request_id) — cardinality blow-up that takes down the metrics backend.
- **Traces without sampling strategy**, either 100% (bankrupt) or 0.1% head-based (never captures the rare error); prefer tail-based or error-biased sampling.
- **No correlation IDs**, so pillars cannot be pivoted between during an incident.
- **Alerting on logs** (string matching) instead of metrics; brittle and slow.
- **Averages instead of histograms** for latency, hiding the tail users actually feel.
- **Vendor-proprietary instrumentation everywhere**, making backend migration a re-instrumentation project; OpenTelemetry avoids this.

## Interview follow-ups
**Q: Metrics or logs for alerting?** A: Metrics. They are cheap, aggregatable, and designed for threshold/burn-rate evaluation over windows. Logs support investigation after the alert; log-based alerts are brittle and expensive at scale.

**Q: How do exemplars help?** A: An exemplar attaches a trace ID to a histogram observation, so from 'p99 is 2.5 s' you click straight into a real slow trace instead of searching. It is the bridge from aggregate to instance.

**Q: What sampling for traces?** A: Tail-based where feasible: buffer spans briefly, keep all errors and slow traces, sample the boring successes. Head-based probability sampling is simpler but discards exactly the rare traces incidents need.

**Q: Why structured logs?** A: Fields (service, trace_id, tenant, error_code) become queryable filters and aggregations instead of regex archaeology, and consistent schemas let pipelines route, sample, and redact reliably.

**Q: A fourth pillar?** A: Continuous profiling is the usual candidate — sampled stack traces showing where CPU/memory goes in production — complementing traces, which show where wall-clock time goes across services.

## Cheat sheet
- Metrics alert, traces localise, logs explain; correlation IDs (trace_id, exemplars) connect them.
- Counters/gauges/histograms; never average latency — histogram buckets preserve percentiles.
- Structured JSON logs with trace_id; level + sampling discipline controls the GB/day.
- W3C traceparent propagation; tail-based sampling keeps errors/slow traces.
- OpenTelemetry for vendor-neutral instrumentation of all three signals.

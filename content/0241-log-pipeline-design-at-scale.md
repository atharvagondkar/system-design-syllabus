---
title: Log pipeline design at scale
group: 12 · Observability
order: 241
---
# Log pipeline design at scale

## Definition
A log pipeline is the system that collects log events from every service and host, transports them reliably, parses and enriches them, routes them to storage tiers, and makes them searchable — at volumes where logs are a data-engineering problem, not a file. Typical architecture: agents/collectors on hosts or sidecars (Fluent Bit, Vector, OpenTelemetry Collector) tail and forward to a buffering layer (Kafka/Kinesis), stream processors parse/filter/redact/route, and sinks write to hot searchable storage (Elasticsearch/OpenSearch, Loki), object storage for cold retention, and specialised destinations (SIEM, audit archive). Design drivers are ingest throughput, cost per GB, query latency, retention, and not losing or leaking the wrong records.

## Intuition
Logs are the highest-volume signal most companies produce, and the pipeline is where observability budgets go to die: verbose services, duplicated shipping, 90-day hot retention of debug noise. It is also security-critical infrastructure — logs contain PII and tokens, are evidence in incidents, and their absence during an outage is its own outage. Treat the pipeline as a product with SLOs: ingest lag, drop rate, query latency, cost per service.

## Diagram

```
[Services] --> [Local buffer/agent] --> [Collector] --> [Hot index]
                                              |--> [Cold object storage]
   never block requests on logging; shed debug first
```

## How it works / Formal theory
**Collection.** Structured JSON from applications with standard fields (timestamp, severity, service, trace_id, tenant) beats regex-parsing text later. Collectors handle backpressure, disk buffering during network partitions, and multiline/stack-trace assembly. Kubernetes: DaemonSet agent per node or sidecar per pod (sidecar isolates noisy tenants, costs more). Sampling and level control at the source are cheapest: DEBUG off in production by default, dynamically raisable per service for bounded periods.

**Buffering and transport.** A Kafka-style buffer decouples producers from indexers: spikes and indexer downtime become lag, not loss. Size for peak × outage tolerance: hypothetical 200,000 events/s at 600 bytes = 120 MB/s ≈ 10 TB/day; a 6-hour indexer outage needs ~2.6 TB of buffer retention. Partition by service/tenant for ordering where needed and to isolate poison-pill records. Compression (gzip/zstd) typically shrinks JSON logs 5–10x in transit and at rest.

**Processing.** Parse, validate schema, enrich (deploy version, region, tenant tier), redact secrets/PII (pattern plus field-based), classify severity, route: errors and security events to hot/SIEM, info to warm, debug sampled or dropped, audit events to immutable archive. Schema-on-write (Elasticsearch) gives fast fielded queries at high indexing cost; label-indexed systems (Loki) index only labels and grep compressed chunks — cheaper ingest, slower broad queries. Columnar object storage (Parquet on S3 + Athena/BigQuery-style query) suits cold analytics and compliance retention at a fraction of hot-index cost.

**Retention tiers.** Hot searchable: 3–14 days. Warm: 30–90 days cheaper storage. Cold/object: 1–7 years for audit/security subsets only. Most log bytes are never queried after 48 hours; tiering is the single biggest cost lever. Per-service quotas and chargeback/showback stop one verbose service taxing everyone; alert on ingest-rate anomalies per service (a log flood is often a bug or an attack).

**Reliability.** Pipeline SLOs: end-to-end lag p95 under a minute for hot tier, drop rate near zero for error/audit classes with explicit shedding policy for debug under overload. Dead-letter handling for unparseable records. The pipeline must not share fate with what it observes: separate cluster/account, and a minimal out-of-band path for critical alerts if the main pipeline dies.

## Worked example
Hypothetical: a platform ingests 8 TB/day raw logs; hot indexing everything for 30 days at an illustrative $0.50/GB-month indexed cost is roughly 8,000 × 30 × 0.5 ≈ $120,000/month before replication overheads — the finance conversation that forces design. Redesign: source-level level discipline cuts volume 40%; routing sends errors/security (5% of bytes) to 30-day hot, info to 7-day hot then object storage, debug sampled 1% except during flagged incidents; compression and columnar cold storage cut cold cost by ~90%. Modelled result: hot footprint falls from 240 TB to under 25 TB, monthly cost drops by roughly three quarters, while incident queries (almost always recent errors) stay fast. Numbers are illustrative — the method is measuring bytes by service/severity/age-of-query and tiering to match actual use.

## Comparisons & trade-offs
| Stage/choice | Strength | Weakness | Watch out |
|---|---|---|---|
| Agent (Fluent Bit/Vector/OTel) | Buffering, parsing at edge | Fleet management | Backpressure config, disk fill |
| Kafka buffer | Absorbs spikes/outages | Another distributed system | Retention sizing, partition skew |
| Elasticsearch/OpenSearch | Fast fielded search | Indexing cost, shard management | Mapping explosions, hot shards |
| Loki-style label index | Cheap ingest/storage | Slow broad text queries | Label cardinality discipline |
| Object storage + Parquet | Cheapest retention | Query latency minutes | Partitioning by time/service |
| SaaS log platform | No ops | Per-GB pricing at scale | Egress/lock-in, PII residency |

## Failure modes & traps
- **Hot-indexing everything for months** — paying premium storage for debug logs nobody queries.
- **Unstructured logs** forcing fragile regex parsing and making redaction unreliable.
- **Secrets/PII in logs** shipped to third parties and retained for years; redact at source and in pipeline, scan continuously.
- **No per-service quotas**: one retry-looping service floods the pipeline and evicts everyone else's logs.
- **Pipeline sharing fate with production** (same cluster/account) so the incident kills the evidence.
- **Silent drops** under backpressure with no drop metrics; shedding must be explicit, prioritised (debug first), and alarmed for error/audit classes.
- **Clock/timestamp chaos**: ingestion time vs event time confusion breaking incident timelines; record both.

## Interview follow-ups
**Q: Elasticsearch or Loki-style storage?** A: Full-text/fielded search speed and aggregations favour Elasticsearch at higher indexing cost; label-indexed chunk storage is far cheaper for Kubernetes-style 'grep my service's logs' workflows. Many estates tier: hot search for errors, cheap storage for the rest.

**Q: How do you stop log costs growing with traffic?** A: Decouple: level discipline and sampling at source, routing by severity, short hot retention with object-storage cold tiers, per-service quotas/showback. Cost should grow with incidents and questions, not raw request volume.

**Q: What happens when the pipeline falls behind?** A: Buffer absorbs lag; shedding policy drops debug/info first, protects error/audit; lag and drop-rate alerts fire. Producers must never block user requests on log shipping — bounded local buffers with explicit drop behaviour.

**Q: How do you handle PII in logs?** A: Don't log it; structured fields with allowlists, redaction in collector and pipeline, scanning for PAN/token patterns, access controls and retention limits on the store, and deletion workflows for erasure requests.

**Q: Kafka in the middle — worth it?** A: At high volume or with multiple sinks (search, SIEM, archive, stream alerts), yes: it decouples and replays. Small estates can ship collector→store directly and add buffering when lag/loss incidents justify it.

## Deep dive — derivations, edge cases and decision rules

**Sizing the buffer and the index separately.** The pipeline has two different capacity problems that are often conflated: surviving an indexer outage, and paying for searchable retention. Let ingest be $\lambda$ events/s of mean size $s$ bytes, compressed by a factor $r$ (compressed size is raw size divided by $r$), replicated $R$ times, and let the buffer need to absorb an outage of $T$ seconds. Buffer storage is then

$$B = \frac{\lambda s T R}{r}$$

while hot-index storage for retention $D$ days, with an index overhead factor $k$ for inverted indexes and doc values and only a fraction $f$ of bytes routed hot, is roughly $H = 86400\,\lambda s D f k R / r$. The asymmetry matters: $B$ scales with outage tolerance, which you choose, whereas $H$ scales with retention and routing fraction, which product and compliance demands choose. Note also that mean event size is a dangerous input: log size distributions are heavy-tailed, so a small share of stack traces and request dumps can dominate $s$. Measure $s$ per severity class, because errors are systematically larger than info lines, which means the class you most want hot is also the most expensive per event. Partition count follows a similar derivation: partitions must cover peak throughput per partition and consumer parallelism, but every extra partition adds file handles, metadata, and rebalancing cost, so partition for the indexer fleet you will actually run, not for a hypothetical one.

**Second example (hypothetical).** Suppose a mid-size platform emits 45,000 events/s averaging 900 bytes: $45{,}000 \times 900 \approx 40.5$ MB/s, or about 3.5 TB/day raw. A 12-hour buffer at compression $r = 6$ and replication $R = 3$ needs $40.5 \times 43{,}200 \times 3 / 6 \approx 875$ GB — modest. Routing only errors and security events, say $f = 0.08$ of bytes, to a 14-day hot index with $k = 1.4$ gives about $3.5 \times 0.08 \times 14 \times 1.4 \times 3 / 6 \approx 2.7$ TB hot, versus roughly 34 TB if everything were hot for 14 days. Sensitivity: if a verbose deploy doubles mean event size to 1,800 bytes (full payloads in every line), buffer and hot storage both double, but the bill shock is worse than linear if the larger lines also compress worse, dropping $r$ from 6 to 4 — then storage rises threefold. Conversely, halving $f$ by sampling info logs at the collector cuts hot cost in half while barely touching incident usefulness, which is why routing fraction is the lever to negotiate first.

**Edge cases beyond the usual list.** Replay after an outage can thundering-herd the indexers: 12 hours of buffer drained at maximum rate saturates merge I/O and makes live logs late, so replay must be rate-limited below spare indexing capacity. Legal hold and erasure requests conflict with immutable audit archives; you need crypto-shredding or field-level redaction workflows designed before the first request arrives. Multi-region estates face data-residency limits that forbid centralising raw logs, forcing regional pipelines with federated query. Label-indexed stores break when a developer adds a high-cardinality label such as user ID, exploding stream count. Finally, deduplication is not free: at-least-once shipping plus retries creates duplicate events, and without a stable event ID, counts used for alerting double-count exactly during incidents.

**Decision rules.** If hot queries are overwhelmingly recent errors, then route by severity and keep hot retention short, because query-age distribution, not ingest volume, should set retention. If multiple consumers (search, SIEM, archive, streaming alerts) need the same stream, then insert a Kafka-style buffer, because fan-out and replay justify operating it; if there is one sink and modest volume, ship directly and spend the effort on collector buffering instead. If a service exceeds its ingest quota, then shed its debug and info classes first and page its owner, because protecting other tenants' error logs matters more than one service's verbosity. If redaction cannot be guaranteed at source, then treat the whole store as sensitive, with access control and short retention, because pattern scrubbing alone will miss novel token formats.

### Sources
- [OpenTelemetry logs concepts](https://opentelemetry.io/docs/concepts/signals/logs/)
- [Apache Kafka documentation](https://kafka.apache.org/documentation/)

## Cheat sheet
- Collector → buffer (Kafka) → process/route → hot search + cold object storage; separate fate from prod.
- Structured JSON, standard fields, trace_id; redact secrets/PII at source and pipeline.
- Tier retention: hot days, warm weeks, cold years for audit/security only.
- Per-service quotas/showback; alert on ingest anomalies and pipeline lag/drop rate.
- Explicit shedding under overload: debug first, error/audit protected; never block requests on logging.

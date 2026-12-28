---
title: Streaming ingestion design (clickstream/events)
group: 14 · Data engineering for systems
order: 275
---
# Streaming ingestion design (clickstream/events)

> 14.1 Pipelines & quality · Priority P0

## Definition

Streaming ingestion is the collector tier that receives high-volume events — clicks, impressions, app telemetry, IoT readings — validates and buffers them, and delivers them durably to a log such as Kafka/Kinesis for downstream processing. It is the front door of every analytics and ML system: design decisions here (schema validation, buffering, loss policy, partitioning key) determine data quality and cost everywhere downstream. The classic prompt: design clickstream ingestion for a product with tens of millions of daily users.

## Intuition

Clients are unreliable, networks drop, and traffic is spiky; downstream consumers want clean, ordered-enough, deduplicatable events. The collector's job is to absorb that mismatch: accept fast, acknowledge only what is durably buffered, shed or degrade gracefully under overload, and never let a malformed event poison the stream. Think of it as a shock absorber between chaotic producers and orderly consumers.

## Diagram

```
[Clients: SDK buffer] --> [Collector] --> [Kafka partitions] --> [Consumers]
   validate schema at edge; malformed -> dead-letter topic
```

## How it works / Formal theory

Architecture: client SDK batches events (e.g., flush every 10 s or 50 events) and sends HTTPS to a load balancer; stateless collector services authenticate, validate against a schema registry, enrich minimally (server timestamp, geo from IP, user-agent parsing), and produce to Kafka partitioned by a key such as user_id or session_id to preserve per-user ordering. Kafka retention (days) decouples ingestion from processing; stream processors (Flink/Spark Streaming) or warehouse loaders consume at their own pace. Sizing maths:

```
events/day = DAU x events_per_user_day
avg EPS = events/day / 86400; peak EPS = avg x peak_factor (3-10x)
bandwidth = peak EPS x avg_event_bytes; storage/day = events x bytes x replication
partitions >= peak EPS / per-partition throughput (~10-50k msg/s typical)
```

Delivery semantics: SDKs retry with backoff, so duplicates are guaranteed; every event carries a client-generated UUID and event timestamp, enabling downstream dedupe. Acknowledgement policy trades loss vs latency: ack after Kafka write with `acks=all` and min in-sync replicas gives durability at some latency; ack-on-receive is faster and loses data on collector crash. Backpressure: when Kafka or collectors saturate, options are client-side buffering, sampling low-value events, or load-shedding with 429s — decided in advance per event priority. Schema validation at the edge rejects or quarantines malformed events to a dead-letter topic with reason codes, never silently drops.

## Worked example

Hypothetical: 20M DAU, 60 events/user/day = 1.2B events/day ≈ 13,900 EPS average; peak factor 5 gives ~70,000 EPS. At 500 bytes/event average, peak ingress ≈ 35 MB/s ≈ 280 Mbps; daily volume 600 GB, ×3 replication = 1.8 TB/day into Kafka, 7-day retention ≈ 12.6 TB before compression (columnar/batch compression typically 3–5x on JSON-ish events). Partitioning by user_id hash into, say, 200 partitions gives ~350 EPS/partition at peak — comfortable — while preserving per-user order for sessionisation. Collectors: if one instance handles 5,000 EPS with validation, peak needs 14 instances plus headroom; autoscale on request rate with pre-warmed minimums for morning ramp. Loss budget stated explicitly: analytics tolerates 0.1% loss; billing-adjacent events travel a separate, stricter path.

## Comparisons & trade-offs

| Choice | Pros | Cons | Notes |
| --- | --- | --- | --- |
| HTTPS collector + Kafka | Full control, portable | Operate collectors | Default interview answer |
| Kinesis/Pub/Sub managed | Less ops, auto-scale | Cost, limits, lock-in | Shard/throughput maths still needed |
| Direct client → Kafka | Fewer hops | Auth/security nightmare | Almost never for public clients |
| Ack after durable write | Minimal loss | Higher latency | For valuable events |
| Ack on receive + buffer | Fast, smooth | Loss on crash | High-volume telemetry |
| Validate at edge | Clean stream | Collector CPU, schema ops | Quarantine, don't drop |

## Failure modes & traps

- **Retry duplicates without event IDs**: every network blip double-counts; UUID + dedupe window downstream is non-negotiable.
- **Hot partitions**: partitioning by a skewed key (one celebrity user, one huge tenant) saturates a single partition while others idle.
- **Clock skew**: client timestamps lie; store both client event time and server receive time, and decide which drives windowing.
- **Schema drift**: app release ships renamed fields; unvalidated, downstream jobs break or silently null. Registry with compatibility checks plus quarantine topic.
- **No load-shedding plan**: a viral spike or retry storm melts collectors, losing everything instead of sampled something. Priority tiers and 429 + jittered backoff.
- **PII in events**: free-text fields and URLs leak emails/tokens into the lake; allowlist fields, scrub at collector, govern retention.
- Oversized events (embedded payloads) blowing message-size limits; store blobs separately, pass references.

## Interview follow-ups

**Q: How do you guarantee no event loss?** A: You don't absolutely; you bound it — SDK disk buffering, retries with IDs, ack after replicated Kafka write, and a stated loss budget per event class with monitoring on drop rates.
**Q: Ordering guarantees?** A: Per-partition only; partition by user/session for local order, accept global disorder, use event time + watermarks downstream.
**Q: Traffic spikes 10x for an hour. What happens?** A: Collectors autoscale, Kafka absorbs burst within retention, consumers lag but catch up; if ingress exceeds provisioned throughput, shed low-priority events first per policy.
**Q: How do schemas evolve safely?** A: Registry-enforced backward compatibility, additive changes, version field on every event, quarantine for violators with producer alerts.
**Q: Cost levers?** A: SDK batching and compression, sampling verbose debug events, tiered retention (hot Kafka days, object storage months), right-sized partitions.

## Deep dive — derivations, edge cases and decision rules

Ingestion sizing is a chain of multiplications, and each link can be the binding constraint. Peak event rate $\lambda_p$ times mean event size $b$ gives ingress bandwidth; multiplied by replication factor $r$ and retention $D$ days, it gives storage; divided by per-partition throughput, it gives minimum partition count. But partitions also bound consumer parallelism, so partition count must satisfy both producer throughput and the maximum consumer group size, and increasing partitions later breaks key-based ordering for existing keys. Batching trades latency for efficiency: an SDK flushing every $T$ seconds or $n$ events adds average delay near $T/2$ while cutting request rate by a factor of $n$, and compression ratio improves with batch size because repeated field names compress across events.

$$\text{bandwidth}=\lambda_p b, \qquad \text{storage}=\lambda_{\text{avg}} b r D, \qquad \text{partitions} \geq \max\left(\frac{\lambda_p}{\text{per-partition rate}}, \text{consumer parallelism}\right)$$

Deduplication has a state-size derivation that interview answers often skip. If duplicates can arrive within a retry window $W$ and each event ID costs $i$ bytes of dedupe state, the dedupe store holds roughly $\lambda W i$ bytes; at high rates and multi-day windows this becomes a serious database in its own right, which is why dedupe is usually windowed, probabilistic with Bloom filters for the long tail, or pushed into the sink via upsert keys. Acknowledgement policy interacts with client buffering: an SDK that buffers on disk for $H$ hours survives outages up to $H$, but its buffer is finite, so the overflow policy — drop oldest, drop newest, or sample — decides which data a long outage destroys, and that choice should be explicit per event class.

**Second hypothetical example.** Suppose, hypothetically, a fitness app has 8 million daily users generating 140 events each, totalling 1.12 billion events per day, about 13,000 per second on average. Morning workout peaks reach five times average, roughly 65,000 events per second; at 350 bytes per event, peak ingress is about 23 MB/s, and daily raw volume is 392 GB, or about 1.2 TB per day stored at replication factor 3 before compression. Sensitivity check: if a new SDK release doubles mean event size to 700 bytes by embedding device metadata, bandwidth and storage double while event rate is unchanged, and collector CPU for validation roughly doubles too — payload discipline is capacity planning. If the peak factor instead rises to ten during a January fitness surge, partitions and collectors sized for five times average saturate even though daily volume barely changes, which is why peak factor, not daily totals, sizes the front door.

Edge cases beyond the standard list include offline queues on devices flushing days of buffered events at once after a holiday, creating a replay storm whose event timestamps are old but arrival rate is a spike. Bot and emulator traffic can dominate a partition key if partitioning uses a low-cardinality field such as app version. A schema registry outage forces a fail-open versus fail-closed choice at collectors: rejecting everything loses real data, accepting everything poisons downstream, and caching last-known schemas is the usual middle path. Null or missing partition keys collapse many producers onto one partition. Consumer rebalances during deploys reprocess in-flight batches, so duplicates spike exactly when teams are watching dashboards. Dead-letter topics accumulate personal data from malformed events, inheriting retention and access-control obligations nobody planned for.

Decision rules: if peak factor exceeds roughly five, then size collectors and partitions for peak and use client buffering plus load shedding for the excess, because average-based sizing fails on the best marketing day. If an event class feeds billing or safety, then acknowledge only after replicated durable write and give it a separate path, because analytics loss budgets must not subsidise it. If dedupe state $\lambda W i$ exceeds what the sink can hold, then shorten the window and accept rare duplicates downstream, stating the bound. If event size is growing release over release, then enforce a payload budget in SDK review, because bytes multiply through bandwidth, storage, and validation CPU simultaneously.

### Sources
- [Apache Kafka documentation](https://kafka.apache.org/documentation/)
- [Amazon Kinesis Data Streams Developer Guide](https://docs.aws.amazon.com/streams/latest/dev/introduction.html)

## Cheat sheet

- Size it: EPS avg/peak, bytes/event, bandwidth, retention × replication, partition count.
- Collector: auth, validate, enrich lightly, produce to Kafka; quarantine bad events with reasons.
- Every event: UUID, client + server timestamps, schema version; duplicates expected, dedupe downstream.
- Partition by user/session for local ordering; watch skew.
- Ack policy = loss/latency trade, stated per event class; load-shed by priority.
- SDK batching + compression + jittered retries protect the front door.

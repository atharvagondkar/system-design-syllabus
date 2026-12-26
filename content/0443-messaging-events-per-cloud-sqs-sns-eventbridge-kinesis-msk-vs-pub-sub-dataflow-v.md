---
title: Messaging/events per cloud: SQS/SNS/EventBridge/Kinesis/MSK vs Pub/Sub/Dataflow vs Service Bus/Event Hubs/Event Grid
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 443
---
# Messaging/events per cloud: SQS/SNS/EventBridge/Kinesis/MSK vs Pub/Sub/Dataflow vs Service Bus/Event Hubs/Event Grid

> 18.3 Data, messaging & edge per cloud · Priority P0

## Definition

Messaging and event services per cloud cover queues (SQS, Pub/Sub subscriptions, Service Bus queues), pub/sub fan-out (SNS, Pub/Sub topics, Event Grid), event buses (EventBridge, Eventarc, Event Grid) and streaming logs (Kinesis/MSK, Pub/Sub + Dataflow, Event Hubs). The design axes are delivery semantics, ordering, retention/replay and throughput shape.

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           |   SQS/SNS/EventBridge/Kinesis/MSK vs   |
           | Pub/Sub/Dataflow vs Service Bus/Event  |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

Queues decouple producers from consumers and absorb bursts; streams retain an ordered log for replay and multiple independent consumers; event buses route facts to interested parties. Picking the wrong primitive — a queue where replay is needed, a stream where work distribution is needed — creates the compensating complexity that fills architecture diagrams.

## How it works

- **AWS**: SQS standard (at-least-once, best-effort ordering, visibility timeout, DLQ) and FIFO (ordering + deduplication within message groups, throughput limits higher with high-throughput mode); SNS fan-out to SQS/Lambda/HTTP; EventBridge bus with content filtering, schema registry, archive/replay; Kinesis Data Streams (sharded, ordered per partition key, retention up to 365 days) and MSK (managed Kafka) for log semantics.
- **GCP**: Pub/Sub topics/subscriptions (at-least-once, ordering keys, exactly-once delivery option per subscription, dead-letter topics, 31-day retention max with seek/replay); Eventarc for event routing from Google sources; Dataflow (Beam) for stream processing; Managed Service for Apache Kafka for Kafka semantics.
- **Azure**: Service Bus queues/topics (sessions for ordering, duplicate detection, transactions, scheduled delivery); Event Grid (push-based event routing, MQTT broker option); Event Hubs (Kafka-compatible streaming, partitions, capture to storage); Queue Storage for simple large-scale queues.

Semantics that decide designs: at-least-once everywhere by default → idempotent consumers with dedupe keys; ordering only within a key/session/partition → choose keys that match the invariant (per order, per device), accepting hot-key limits; visibility/ack deadlines must exceed p99 processing time or redelivery storms follow; DLQs need alarms and redrive tooling, not just existence.

```
consumer_capacity = partitions_or_concurrency × per_consumer_throughput
lag_growth = ingest_rate − consume_rate  (alert on lag age, not just depth)
dedupe_window must exceed max redelivery horizon
```

Stream processing (Flink, Dataflow, Spark Structured Streaming, ksqlDB) adds windowing, watermarks and stateful joins; exactly-once end-to-end requires transactional sinks or idempotent writes — the broker alone cannot promise it.

Event design standards prevent the usual sprawl: past-tense fact names (OrderPlaced, PaymentFailed), envelope with event id, timestamp, schema version, correlation and causation ids, and payloads carrying identifiers rather than whole aggregates where consumers can fetch current state. Producers publish via transactional outbox so database commits and events cannot diverge; consumers store processed event ids for dedupe. Contract tests in CI verify producers and consumers against the registry, so a schema change fails a build instead of a production consumer at midnight.

## Worked example

Hypothetical order platform: 20k orders/minute peak, per-order event ordering required, fraud scoring needs replayable history, notifications are fire-and-forget. Design: order events to a partitioned stream (Kinesis/MSK, Pub/Sub ordering keys, Event Hubs) keyed by order_id, retained 7 days; consumers: fulfilment (consumer group), fraud (stream processing with state), analytics (capture to lake). Notification tasks go to a queue (SQS/Service Bus) with DLQ and idempotent senders. EventBridge/Event Grid carries domain facts (OrderPlaced) to loosely coupled subscribers with schema versioning. Lag alert: oldest unprocessed message age > 2 minutes pages; DLQ depth > 0 tickets with redrive runbook.

Throughput testing with production-shaped keys and payload sizes belongs in load tests, because partition and ordering behaviour only reveals itself under realistic skew.

## Comparisons & trade-offs

| Dimension | AWS | GCP | Azure |
|---|---|---|---|
| Queue | SQS (+FIFO) | Pub/Sub subscriptions | Service Bus, Queue Storage |
| Fan-out/bus | SNS, EventBridge | Pub/Sub, Eventarc | Event Grid, Service Bus topics |
| Stream log | Kinesis, MSK (Kafka) | Pub/Sub seek, Managed Kafka | Event Hubs (Kafka API) |
| Ordering | FIFO groups, partition keys | Ordering keys | Sessions, partitions |
| Replay | Kinesis retention, EventBridge archive | Pub/Sub seek (≤31 days) | Event Hubs retention/capture |

## Failure modes & traps

Non-idempotent consumers double-charging on redelivery; visibility timeout shorter than processing time; single partition key hot-spotting throughput; DLQ without monitoring becoming a silent data graveyard; ordering assumed globally instead of per key; payloads stuffed into messages instead of claim-check pattern with object storage; schema changes breaking consumers without registry/versioning.

## Interview follow-ups

**Q: Queue vs stream for job processing?** A: Queue for work distribution with per-message ack/DLQ; stream when multiple consumers need the same ordered history or replay.

**Q: Exactly-once claims?** A: Achieve effectively-once with idempotent producers/consumers, transactional outbox and dedupe stores; broker features narrow but do not close the gap.

**Q: Poison message handling?** A: Max receive count → DLQ, alarm, inspect, fix, redrive; circuit-break consumer if error rate spikes.

**Q: Cross-region events?** A: Replicate topics/queues with regional consumers and idempotent processing; accept ordering loss across regions, design invariants accordingly.

**Q: Backpressure strategy?** A: Scale consumers on lag age, shed low-priority traffic, producer rate limits, load-level with queue depth budgets.

## Cheat sheet

- SQS/Pub/Sub/Service Bus for queues; Kinesis/MSK/Event Hubs for replayable logs; EventBridge/Eventarc/Event Grid for routing facts.
- At-least-once default: idempotent consumers, dedupe keys, DLQs with alarms.
- Ordering is per key/session/partition — choose keys by invariant.
- Alert on lag age; size partitions for peak consumer throughput.
- Claim-check pattern for large payloads; schema registry for evolution.

## Primary sources


- AWS Documentation, Choosing an AWS compute service (EC2, Lambda, ECS/EKS, Fargate, Batch): https://docs.aws.amazon.com/decision-guides/latest/decision-guides/choosing-aws-compute-service.html?tag=sekin0c-20
- Google Cloud Documentation, Gemini Enterprise Agent Platform name changes (Vertex AI -> Agent Platform, Agent Engine -> Agent Runtime, Vertex AI Search -> Agent Search, Vector Search 2.0 -> Agent Retrieval): https://cloud.google.com/gemini-enterprise-agent-platform/vertex-ai-name-changes
- Microsoft Learn, What is Foundry IQ? (Azure AI Search is now Foundry IQ; agentic retrieval): https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/what-is-foundry-iq

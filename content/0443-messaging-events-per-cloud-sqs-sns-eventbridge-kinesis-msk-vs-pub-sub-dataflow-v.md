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

## Deep dive — derivations, edge cases and decision rules

### Visibility timeouts and drain-time arithmetic

Queue-based systems (SQS, Service Bus, Pub/Sub subscriptions) redeliver a message when its visibility or ack deadline expires before acknowledgement. If processing time $P$ has a heavy tail, the redelivery probability is simply $\Pr[P > V]$ for timeout $V$, and each redelivery multiplies work: expected executions per message approach $1/(1-\Pr[P>V])$ when redeliveries are independent. Setting $V$ at p99 processing time therefore still redelivers $1\%$ of messages, which at $50$ million messages/day is $500{,}000$ duplicate executions daily — harmless only if consumers are idempotent. Backlog recovery obeys separate arithmetic:

$$T_{drain} = \frac{B}{\mu - \lambda}, \qquad \mu = n_{consumers} \times \mu_{each}$$

where $B$ is backlog, $\lambda$ arrival rate, and $\mu$ total consume rate. The denominator is the lesson: running consumers at $95\%$ of arrival rate makes drain time after any incident enormous, because only the $5\%$ surplus clears the backlog.

### Second example: courier location ingestion

Consider a hypothetical delivery platform ingesting location pings from $60{,}000$ couriers every $10$ seconds: $6{,}000$ messages/second, each $600$ bytes, keyed by courier for ordering into a partitioned stream (Kinesis/MSK, Pub/Sub ordering keys, Event Hubs). A downstream ETA consumer processes $400$ messages/second per instance, so $15$ instances match arrival rate exactly and $20$ give $\mu=8{,}000$/second. When a deploy stalls consumers for $10$ minutes, backlog reaches $6{,}000 \times 600 = 3.6$ million messages; with $20$ instances the surplus is $2{,}000$/second and drain takes $1{,}800$ seconds, during which ETAs are computed from stale positions. Sensitivity: autoscaling to $40$ instances on lag age raises surplus to $10{,}000$/second and cuts drain to $6$ minutes, while merely doubling partition count without adding consumers changes nothing because $\mu$ is consumer-bound. If ping interval halves to $5$ seconds during peak, $\lambda$ doubles to $12{,}000$/second and the $20$-instance fleet never drains at all; the correct response is sampling pings under load, since location data loses value with age and dropping stale pings beats processing them late.

### Failure modes with sharp edges

Ordering keys with skewed activity (one courier, one celebrity account, one hot device) cap throughput at a single partition while dashboards show idle capacity elsewhere. Dead-letter queues that receive poison messages also receive the messages behind them in FIFO/session designs, stalling an entire key. Exactly-once delivery options still cannot make a non-transactional downstream write exactly-once. Schema evolution that adds a required field breaks old consumers during rolling deploys, filling DLQs with valid new messages. Retention shorter than the longest plausible consumer outage converts a recoverable lag into permanent data loss.

### Decision rules

- If $\Pr[P>V]$ exceeds $0.1\%$ at production volume, then raise $V$ or heartbeat-extend deadlines, and verify idempotency before either.
- If consumer headroom $\mu/\lambda$ is under $1.3$ at peak, then autoscale on lag age or shed load; incident drain time will otherwise exceed retention.
- If data value decays with age (telemetry, locations), then drop or sample stale messages instead of guaranteeing delivery of obsolete facts.
- If one ordering key can exceed a partition's throughput, then split the key or relax ordering for that entity class by design, not by accident.

Payload design interacts with all of these limits. Messages carrying full aggregates duplicate state that consumers could fetch, inflate broker storage and network cost, and create versioning coupling between producer schema and every consumer. The claim-check pattern — store the payload in object storage, send a reference plus identifiers — keeps messages small and lets consumers fetch current state, at the price of an extra read and a consistency question about which version they fetched. For events that are facts about the past, embedding the relevant fields is correct; for notifications that something changed, references age better.

### Sources

- [Amazon SQS visibility timeout](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-visibility-timeout.html)
- [Google Cloud Pub/Sub message ordering](https://cloud.google.com/pubsub/docs/ordering)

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

---
title: Message queues vs pub-sub vs event streams
group: 7 · Async & streaming
order: 143
---
# Message queues vs pub-sub vs event streams

> 7.1 Queues & pub-sub · Priority P0

## Definition

A **message queue** delivers each message to exactly one consumer from a competing pool, removing it after acknowledgement — work distribution. **Pub-sub** delivers each message to every interested subscriber — event broadcast, typically without retention for offline subscribers. An **event stream** (log) retains messages in an ordered, replayable sequence that consumers read at their own pace with independent offsets — broadcast plus history. RabbitMQ/SQS exemplify queues, SNS/Redis pub-sub exemplify pub-sub, Kafka/Kinesis exemplify streams. Modern systems blur lines, but retention, delivery cardinality and replay remain the distinguishing axes.

## Intuition

Ask three questions. Should each message be processed once by one worker, or seen by everyone? Must a consumer that was offline catch up, or is stale news worthless? Must history be replayable for new consumers, debugging or reprocessing? A job queue answers once/one/no-replay. A notification fan-out answers everyone/now/no-history. An order-events backbone answers everyone/catch-up/replay. Choosing wrong shows up as lost events (pub-sub used as a queue), duplicated work (queue semantics expected from broadcast), or inability to rebuild state (no retained log).

## Diagram

```text
Queue:    Producer --> [queue] --> one consumer of pool (work sharing)
Pub-sub:  Publisher --> [topic] --> every subscriber gets a copy
Stream:   Producer --> [retained log] --> consumers at own offset, replay
Retention + replay is the stream difference; ack-delete is the queue one.
```

## How it works / Formal theory

Queue: producers enqueue, consumers compete, ack deletes, visibility timeout redelivers unacked messages. Ordering usually best-effort or per-group FIFO. Pub-sub: topic fan-out to subscriptions; delivery to connected subscribers, sometimes with short retention. Stream: partitioned append-only log; consumers track offsets, retention by time/size, replay by resetting offset; ordering per partition.

```
                Cardinality    Retention        Replay     Ordering
Queue           1 consumer     Until acked      No         Best-effort / FIFO group
Pub-sub         All subscribers None/short     No         Usually none
Event stream    All consumer groups Time/size-based Yes, via offset Per partition
```

Throughput and latency profiles differ: queues optimise per-message ack/delete, streams optimise sequential append/read with batching, reaching millions of messages/sec per cluster. Backpressure also differs: queues hide backlog in depth metrics; streams expose consumer lag per partition.

## Worked example (hypothetical)

Hypothetical: an e-commerce platform with three flows. Image resizing jobs: queue — each job processed once by any worker, retries on failure, no replay value. OrderPlaced events consumed by inventory, billing, analytics and notifications, with new consumers added quarterly needing historical replay: event stream with 7-day retention, each service its own consumer group. Live price updates to connected browsers: pub-sub — a browser offline for a minute wants the current price, not 60 stale updates. Using pub-sub for OrderPlaced would lose events for any service down during publication; using a queue would deliver each order to only one of the four services; using a stream for browser prices wastes retention and forces offset management for ephemeral data.

## Comparisons & trade-offs

| Aspect | Queue | Pub-sub | Event stream |
| --- | --- | --- | --- |
| Delivery | One competing consumer | All subscribers | All consumer groups |
| Retention | Until ack | None/short | Time/size policy, replayable |
| Ordering | Optional FIFO | Rare | Per partition |
| Scaling consumers | Add workers | Add subscribers | Add partitions + consumers |
| Typical systems | SQS, RabbitMQ | SNS, Redis pub-sub | Kafka, Kinesis, Pulsar |
| Failure mode if misused | Broadcast work done once | Offline consumers lose events | Over-engineered ephemeral data |

## Failure modes & traps

- Pub-sub for must-not-lose events; any subscriber downtime loses messages.
- Expecting queue-style work distribution from a stream without consumer groups, duplicating processing.
- No retention planning on streams: replay needs exceed retention window during an incident.
- Ordering assumptions beyond per-partition/per-group guarantees.
- One system forced for all flows instead of matching pattern to flow.

## Interview follow-ups

**Q: Queue vs stream for task processing?** A: Queue gives per-message ack, visibility timeout and DLQ semantics; streams require offset management and poison messages block partitions.

**Q: When is pub-sub correct despite loss risk?** A: Ephemeral, superseding data — live prices, presence, cache invalidation hints — where stale messages have no value.

**Q: How does Kafka serve both queue and pub-sub patterns?** A: Consumer groups: within a group partitions divide among consumers (queue-like), across groups every group sees all messages (pub-sub-like), with retention enabling replay.

**Q: What decides retention length?** A: Replay/recovery needs: longest consumer outage plus reprocessing time, balanced against storage cost.

**Q: Ordering across the three?** A: Streams per partition, FIFO queues per group, pub-sub generally unordered; design keys accordingly.

Hybrid designs are common and legitimate: a stream as the durable backbone, with queue-like consumption per service, and pub-sub for ephemeral notifications derived from the stream. The architectural discipline is naming, for each flow, its cardinality, retention and replay requirements before choosing technology, because retrofitting retention onto a pub-sub flow after an incident is impossible — the events are gone. Schema governance grows with broadcast patterns too: queue payloads have one consumer to coordinate with, while stream events accumulate consumers over years, demanding backward-compatible schema evolution and a registry. Budget for that governance when choosing broadcast; it is the hidden cost behind the flexibility.

A concise decision rule for interviews: one worker per message means queue; everyone, only now, means pub-sub; everyone, with history and replay, means stream. State retention and ordering scope alongside the choice, because those follow from the pattern and constrain downstream design.

## Deep dive — derivations, edge cases and decision rules

The three patterns differ in two measurable quantities: delivery cardinality $c$ (how many independent consumers receive each message) and retention $T$ (how long a message survives after publication). Storage and bandwidth follow directly. A queue stores each message once until ack, so steady-state storage is $\lambda s \bar{w}$ by Little's law, where $\lambda$ is arrival rate, $s$ message size and $\bar{w}$ mean time in queue. Pub-sub stores nothing but multiplies egress: fan-out bandwidth is $\lambda s c$, paid immediately, with loss for any subscriber whose connection drops. A retained stream stores $\lambda s T$ times replication factor, independent of consumer count, and pays egress per consumer group as groups read. The crossover is therefore arithmetic: broadcast to $c$ consumers over a retention window costs a stream $\lambda s T r$ of storage once, whereas emulating broadcast with $c$ separate queues costs $c$ copies of storage and $c$ producer writes. Consumer lag in a stream is also derivable: if a group consumes at rate $\mu < \lambda$, lag grows at $\lambda - \mu$ messages/sec and time-to-catch-up after a burst is backlog divided by $\mu - \lambda_{\text{steady}}$, which is why lag in seconds, not messages, is the alertable quantity:

$$
\text{lag}_{\text{seconds}} \;=\; \frac{\text{head offset} - \text{consumer offset}}{\lambda}, \qquad
\text{storage} \;=\; \lambda \, s \, T \, r
$$

Second worked example (hypothetical): a telemetry pipeline emits 80,000 events/sec at 300 bytes, i.e. 24 MB/sec, with twelve independent consumers (alerting, billing, warehouse, ML features, and eight others). As pub-sub, egress is $24 \times 12 = 288$ MB/sec and any consumer down for ten minutes permanently loses 48 million events. As twelve queues fed by a fan-out writer, storage is duplicated twelve ways and the writer becomes the bottleneck and a partial-failure source. As a stream with 3-day retention and replication factor 3, storage is $24 \text{ MB/s} \times 259{,}200 \text{ s} \times 3 \approx 18.7$ TB before compression — large but a single copy logically, and a new consumer can replay three days to bootstrap. Sensitivity: cutting retention to 12 hours drops storage to about 3.1 TB but means a consumer outage over a long weekend is unrecoverable; raising message size to 3 KB multiplies every figure by ten and makes schema discipline (send IDs, not blobs) the dominant cost lever. If only one consumer ever reads the data and it must process each item exactly once-ish with per-item retry, the queue wins on simplicity at any of these scales.

Edge cases blur the categories in dangerous ways. A stream consumer group with one consumer per partition behaves like a queue until a poison record blocks a partition, because there is no per-message ack to skip it. Pub-sub with durable subscriptions (SNS-to-SQS, Redis Streams consumer groups, MQTT persistent sessions) is really a queue per subscriber wearing pub-sub clothing — price it as such. Ordering is per partition or per FIFO group in every pattern; none gives global order without serialising throughput to one lane. Exactly-once delivery does not exist in any of the three; the stream's replayability at least makes deduplication auditable via offsets.

Decision rules: choose a queue when $c = 1$ logical consumer, per-message retry/DLQ semantics matter, and replay has no value. Choose pub-sub only when messages are superseded by newer ones within seconds and loss during disconnect is acceptable — presence, live prices, cache-invalidation hints. Choose a stream when $c \geq 2$ independent consumers, when a future consumer may need history, or when required catch-up after outage exceeds minutes; set retention $T$ to at least the longest plausible consumer outage plus reprocessing time, commonly 3–7 days, and alert when consumer lag in seconds exceeds half of $T$. If fan-out $c$ exceeds roughly 50 ephemeral subscribers, pub-sub egress usually beats per-subscriber queues; if messages exceed ~100 KB, store payloads in object storage and pass references in all three patterns.

### Sources

- [Apache Kafka documentation](https://kafka.apache.org/documentation/)
- [Redis documentation](https://redis.io/docs/)

## Cheat sheet

- Queue: one consumer, ack deletes, work distribution.
- Pub-sub: all subscribers, ephemeral, lossy for offline consumers.
- Stream: retained ordered log, consumer groups, replay via offsets.
- Choose by cardinality, retention and replay needs per flow.

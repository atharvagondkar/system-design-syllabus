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

## Cheat sheet

- Queue: one consumer, ack deletes, work distribution.
- Pub-sub: all subscribers, ephemeral, lossy for offline consumers.
- Stream: retained ordered log, consumer groups, replay via offsets.
- Choose by cardinality, retention and replay needs per flow.

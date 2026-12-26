---
title: Queue semantics: visibility timeout, ack, redelivery, DLQ
group: 7 · Async & streaming
order: 144
---
# Queue semantics: visibility timeout, ack, redelivery, DLQ

> 7.1 Queues & pub-sub · Priority P0

## Definition

Queue semantics define what happens between a consumer receiving a message and finishing it. **Visibility timeout**: after delivery, the message is hidden from other consumers for a window; if not acknowledged/deleted within it, the message reappears for redelivery. **Ack** confirms processing and removes the message. **Redelivery** repeats delivery after timeout or nack, giving at-least-once semantics. A **dead-letter queue (DLQ)** receives messages that exceed a maximum receive count, isolating poison messages for inspection instead of infinite retry loops.

## Intuition

The visibility timeout is a lease on processing: long enough to finish the work, short enough that a crashed consumer's message returns promptly. Every parameter is a trade-off between duplicate processing (timeout too short, slow consumer still working when redelivery starts) and recovery latency (timeout too long, crashed consumer's work waits). The DLQ is the admission that some messages will never succeed — malformed payloads, deleted references — and must be quarantined rather than blocking or looping forever.

## Diagram

```text
Producer --> Queue --> Consumer receives (visibility timeout starts)
                          | success: ack/delete
                          | crash/timeout: message reappears (redelivery)
                          | poison: receive count > max --> DLQ
SQS: visibility default 30s, max 12h. At-least-once: dedupe consumers.
```

## How it works / Formal theory

SQS model: receive sets visibility timeout (default 30 s, max 12 hours — [AWS SQS queue docs](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/creating-sqs-standard-queues.html)); consumer deletes on success, extends visibility via ChangeMessageVisibility for long work, or lets it expire for redelivery. Receive count increments per delivery; redrive policy moves messages to DLQ after maxReceiveCount (commonly 3–5). RabbitMQ model: manual ack/nack, prefetch limits unacked messages per consumer, dead-letter exchanges route nacked/expired messages. Kafka has no per-message visibility; offsets commit after processing, redelivery is replay from last committed offset, and poison messages need application-level DLQ topics.

```
Visibility timeout sizing: > p99 processing time + margin
  too short -> duplicates while original still processing
  too long  -> crash recovery delayed by full timeout
At-least-once = ack after processing. Ack before processing = at-most-once (loss risk).
DLQ policy: maxReceiveCount 3-5, alarm on DLQ depth > 0, replay tooling after fix
```

Idempotent consumers remain mandatory: redelivery is normal operation, not an anomaly.

## Worked example (hypothetical)

Hypothetical: an image-processing queue, processing time p50 8 s, p99 45 s. Visibility timeout set to 30 s causes ~5% of jobs to reappear while still processing, duplicating expensive work and racing writes to the same output. Raising timeout to 90 s eliminates most duplicates but a crashed worker's job now waits up to 90 s for redelivery — acceptable for images, not for payment webhooks. Better: heartbeat extension — worker extends visibility every 20 s while processing, timeout 30 s — combining prompt crash recovery with no false redelivery. Poison handling: a corrupt image crashes the processor repeatedly; after 3 receives it lands in the DLQ, alarm fires, engineers inspect payload, fix decoder, redrive DLQ messages back to the main queue.

## Comparisons & trade-offs

| Mechanism | SQS | RabbitMQ | Kafka |
| --- | --- | --- | --- |
| In-flight hiding | Visibility timeout | Unacked until ack/nack | Offset not yet committed |
| Redelivery trigger | Timeout expiry | Nack/requeue, consumer disconnect | Restart from committed offset |
| Poison isolation | DLQ via redrive policy | Dead-letter exchange | App-level DLQ topic |
| Ordering | FIFO queues per group | Per queue, single consumer caveats | Per partition |
| Backpressure | Consumer pull rate | Prefetch limit | Consumer poll rate, lag metrics |

## Failure modes & traps

- Visibility timeout shorter than p99 processing time, manufacturing duplicates.
- Acking before processing completes (or before effects commit), converting crashes into message loss.
- No DLQ, so one poison message loops forever consuming consumer capacity.
- DLQ without alarms or replay tooling — a silent graveyard.
- Retry without backoff/jitter, hammering a failing downstream dependency.

## Interview follow-ups

**Q: Size a visibility timeout.** A: Above p99 processing time with margin, or use heartbeat extension for variable-duration work.

**Q: Why do duplicates still occur with correct timeouts?** A: Crash after processing before ack, network delays, and redelivery races are inherent to at-least-once.

**Q: DLQ maxReceiveCount trade-off?** A: Too low quarantines transient failures; too high wastes capacity retrying poison. 3–5 with backoff is typical.

**Q: Kafka poison message handling?** A: Skip-and-DLQ in consumer logic, or pause partition; never let one record block a partition indefinitely.

**Q: Prefetch/backpressure role?** A: Limits in-flight messages per consumer so slow consumers do not hoard work others could process.

Operational metrics complete the semantics: queue depth, age of oldest message, receive-count distribution, DLQ depth and redelivery rate. Age of oldest message is usually the best user-facing SLO proxy, because depth alone says nothing about processing speed. Alerting should distinguish a growing backlog from a poison-message loop: the first needs capacity, the second needs quarantine. Redrive procedures deserve rehearsal — bulk-moving DLQ messages back after a fix can overwhelm downstream systems if done without rate limiting, recreating the incident that filled the DLQ.

Visibility and ack choices should be reviewed whenever processing time distribution changes — a downstream dependency slowing down silently converts a correct timeout into a duplicate generator. Dashboards plotting processing p99 against configured timeout make that drift visible before it corrupts work.

Queue configuration should be version-controlled and reviewed like code, because visibility timeouts, redrive policies and DLQ wiring are correctness parameters. Console-clicked queue settings drift silently and surprise teams during incidents.

## Cheat sheet

- Visibility timeout = processing lease; size above p99 or extend by heartbeat.
- Ack after effects commit; redelivery is normal, consumers idempotent.
- DLQ after 3–5 receives, with alarms and redrive tooling.
- Kafka: offsets instead of visibility; poison handling is application logic.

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

## Deep dive — derivations, edge cases and decision rules

Visibility timeout sizing is a tail-probability calculation. Let processing time $X$ have distribution $F$; a delivery duplicates work whenever $X$ exceeds the visibility timeout $V$ and the original consumer later succeeds, so the false-redelivery rate is approximately $P(X > V) = 1 - F(V)$, independent of queue depth. Expected deliveries per message follow a geometric series over failure modes: if each attempt independently fails transiently with probability $p$, expected attempts are $1/(1-p)$, and the probability a message reaches a DLQ with maxReceiveCount $k$ is $p^k$ for transient failures but $1$ for poison. That asymmetry is how $k$ should be chosen — large enough that $p^k$ is negligible for realistic $p$, small enough that poison messages stop consuming capacity quickly. Heartbeat extension changes the trade: with extension every $h$ seconds, crash-recovery latency is bounded by roughly $V$ while false redelivery requires the heartbeat mechanism itself to stall, so $V$ can shrink toward a few multiples of $h$ regardless of the processing-time tail:

$$
P_{\text{duplicate}} \approx 1 - F(V), \qquad
E[\text{attempts}] = \frac{1}{1-p}, \qquad
P_{\text{DLQ} \mid \text{transient}} = p^{\,k}
$$

Second worked example (hypothetical): a payment-webhook consumer processes 2 million messages/day, processing time p50 2 s, p99 20 s, p99.9 60 s. Setting $V = 30$ s puts roughly 0.4% of deliveries past the timeout — about 8,000 duplicate processings/day, each risking a double ledger post if idempotency is imperfect. Setting $V = 300$ s makes duplicates negligible but a crashed consumer's message waits up to five minutes, breaching a 60-second processing SLO for the unlucky few. Heartbeats every 10 s with $V = 30$ s get both: false redelivery needs a 30-second heartbeat stall, and crash recovery stays near 30 s. For the DLQ, if transient downstream failure probability per attempt is $p = 0.05$ during an incident, $k = 3$ sends $0.05^3 = 0.0125\%$ of healthy messages to the DLQ — 250 messages/day of false quarantine — while $k = 5$ reduces that to under one per day but lets a poison message burn five attempts; with backoff between attempts, five is usually the right side of the trade. Sensitivity: if $p$ rises to 0.3 in a partial outage, even $k = 5$ quarantines $0.24\%$ of traffic, which argues for pausing consumption or extending backoff during known dependency outages rather than raising $k$ indefinitely.

Edge cases: the ack itself can be lost after successful processing, so duplicates occur even with perfect timeouts — idempotency keys are not optional. In FIFO queues, one poison message blocks its entire message group, so DLQ policy is also an ordering-unblocking policy. Visibility extension has a hard ceiling (12 hours from first receive in SQS), so jobs longer than that need checkpointing into a new message, not longer leases. Redriving a DLQ without fixing the root cause, or without rate limiting, replays the incident; and a DLQ whose retention is shorter than the main queue can silently delete quarantined messages before anyone looks.

Decision rules: set $V$ at or above p99.9 processing time plus margin when heartbeats are unavailable; with heartbeats, set $V \approx 3h$ and heartbeat at $V/3$. Choose $k$ from measured transient failure rate so that $p^k$ times daily volume is below your false-quarantine budget, typically $k = 3$–$5$ with exponential backoff and jitter between attempts. Alarm on any DLQ depth above zero for payment-like flows, and on oldest-message age rather than depth for SLOs. If duplicate rate exceeds about 0.1% of deliveries, the timeout or heartbeat is mis-sized — treat it as a configuration bug, not background noise.

### Sources

- [Amazon SQS visibility timeout](https://docs.amazonaws.cn/en_us/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-visibility-timeout.html)
- [RabbitMQ documentation](https://www.rabbitmq.com/docs)

## Cheat sheet

- Visibility timeout = processing lease; size above p99 or extend by heartbeat.
- Ack after effects commit; redelivery is normal, consumers idempotent.
- DLQ after 3–5 receives, with alarms and redrive tooling.
- Kafka: offsets instead of visibility; poison handling is application logic.

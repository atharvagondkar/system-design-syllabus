---
title: Backpressure and consumer lag management
group: 7 · Async & streaming
order: 161
---
# Backpressure and consumer lag management

## Definition
Backpressure is a mechanism by which a slow downstream stage signals upstream to slow down, buffer, or shed load instead of being overwhelmed. In Kafka-style systems the visible symptom is consumer lag: the distance between the latest offset in a partition and the consumer group's committed offset, expressed in messages or, more usefully, in time. Lag management means detecting, bounding, and draining lag while deciding what to drop, defer, or scale when consumers cannot keep up.

## Intuition
A queue does not remove overload; it moves it in time. If producers write 10,000 messages/sec and consumers process 8,000/sec, the backlog grows 2,000/sec forever, and every message's delay grows with it. Backpressure makes that imbalance explicit and forces a choice — add capacity, slow producers, prioritise, or discard — rather than letting memory, disk, or latency discover it for you.

## Diagram

```
[Producers] --> [Broker partitions: log] --> [Consumer group]
                       |  lag = end - committed
                       v
                 [Lag-time alert] --> scale consumers / shed / limit producers
```

## How it works / Formal theory
Reactive Streams formalises demand signalling: a subscriber requests N items, the publisher sends at most N. TCP flow control, HTTP/2 stream windows, and credit-based protocols do the same at transport level. Kafka consumers pull, so backpressure is implicit: a slow consumer simply fetches less, and lag accumulates in the broker's log (bounded by retention). The key quantities:

```
lag_messages = log_end_offset - committed_offset
lag_time ≈ lag_messages / consumption_rate
drain_time = lag_messages / (max_consumption_rate - produce_rate)
```

If max consumption rate ≤ produce rate, drain time is infinite: scaling or shedding is mandatory, not optional. Lag in time is the alertable metric — 1 million messages is trivial at 100,000/sec (10 seconds) and an outage at 100/sec (2.8 hours). Levers, in order: scale consumers up to partition count; increase partitions (with ordering caveats); make processing cheaper (batching, avoiding per-message DB round trips); parallelise within a partition while preserving per-key order; shed or defer low-priority traffic to a separate topic; apply producer-side rate limits or quotas. Bounded buffers with explicit overflow policy (block, drop oldest, drop newest, spill to disk) beat unbounded queues, which convert overload into memory exhaustion and extreme latency.

## Worked example
Hypothetical: a notifications topic receives 15,000 messages/sec across 30 partitions. Each consumer instance processes 1,200/sec; 15 instances give 18,000/sec capacity, a 20% headroom. A downstream email provider slows, per-message latency doubles, and effective capacity falls to 9,000/sec. Lag grows at 6,000/sec; after 10 minutes it is 3.6 million messages, about 6.7 minutes of lag time at the reduced rate. Adding 15 more instances (up to the 30-partition ceiling) restores 18,000/sec; drain time = 3.6M / (18,000 − 15,000) = 1,200 seconds, so 20 minutes to catch up. If the provider stays slow and capacity caps at 12,000/sec even with 30 consumers, lag never drains: the team sheds marketing notifications to a deferred topic (3,000/sec) so transactional messages keep flowing, and alerts on lag time exceeding 5 minutes rather than message count.

## Comparisons & trade-offs

| Strategy | Effect | Risk |
|---|---|---|
| Scale consumers | More parallelism to partition limit | Cost; downstream may be the bottleneck |
| More partitions | Raises parallelism ceiling | Key remapping, ordering break |
| Bounded buffer + drop | Protects latency/memory | Data loss must be acceptable and visible |
| Producer rate limiting | Stops lag growth at source | Pushes pain to producers/users |
| Priority split into topics | Protects critical traffic | More pipelines to operate |
| Batch processing per message | Higher throughput per consumer | Added latency, partial-failure handling |

## Failure modes & traps
- Alerting on lag message count without converting to time; thresholds become meaningless as rates change.
- Unbounded in-memory queues in consumers that fetch eagerly, turning broker-side lag into OOM kills and rebalance storms.
- Scaling consumers when the bottleneck is a downstream database; more consumers just overload it faster.
- Retention shorter than worst-case lag: messages expire before consumption during a long incident — silent data loss.
- Retry loops without backoff or jitter amplifying load exactly when the system is least able to handle it.
- Head-of-line blocking: one poison message or slow key stalls a whole partition while lag metrics look average.

## Interview follow-ups
**Q1: Lag is growing but CPU is low. Where do you look?** Downstream latency (DB, HTTP calls), per-message synchronous work, GC pauses, partition skew, or a single hot partition. Lag is a symptom; find which stage's service time increased.
**Q2: How do you decide drop vs buffer?** By data value and freshness: stale metrics or superseded updates can drop; financial events cannot. Make the policy explicit, counted, and alerted.
**Q3: Consumers at partition limit and still behind. Options?** Optimise processing, batch downstream calls, increase partitions (accepting remapping), split traffic by priority, or shed load at producers.
**Q4: Why is lag time better than lag count for SLOs?** It maps directly to user-visible staleness and stays meaningful across rate changes.

## Cheat sheet
- Lag time = lag messages / consumption rate; alert on time.
- Drain time = backlog / (capacity − produce rate); if capacity ≤ produce rate, it never drains.
- Consumer parallelism ceiling = partition count.
- Bounded buffers with explicit overflow policy; never unbounded queues.
- Retention must exceed worst-case lag or data expires unconsumed.
- Shed low-priority traffic to protect critical flows.

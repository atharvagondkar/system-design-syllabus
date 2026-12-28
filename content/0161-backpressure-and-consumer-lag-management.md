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

## Deep dive — derivations, edge cases and decision rules

### Demand signalling as a control loop

Backpressure is best modelled not as a queue size but as a feedback controller. Let $\lambda(t)$ be the admitted produce rate, $\mu(t)$ the completion rate, and $Q(t)$ the backlog. Then $\frac{dQ}{dt} = \lambda(t) - \mu(t)$ whenever $Q(t) > 0$, and stability over any long window requires $\bar{\lambda} \le \bar{\mu}$; no buffer, however large, changes that inequality, it only changes how long a violation takes to become visible.

$$\frac{dQ}{dt} = \lambda(t) - \mu(t), \qquad L = \lambda W_q, \qquad \text{throughput} \le \frac{W}{RTT}$$

Credit-based protocols make the controller explicit: a subscriber grants $c$ credits, the publisher may send at most $c$ items, and each completion returns credit, so in-flight work is bounded by $c$ and the publisher's rate is throttled to the subscriber's completion rate automatically. The sizing question is how much credit to grant. If round-trip signalling delay is $d$ seconds and the consumer completes $\mu$ items per second, then credits below $\mu d$ starve the consumer while it waits for replenishment, while credits far above $\mu d$ merely relocate the queue to the consumer's memory.

Little's Law ties the observable together: mean backlog $L = \lambda W_q$, where $W_q$ is mean waiting time, so lag time is not a derived nicety but the quantity users feel. Scale on lag time and its derivative: if $\frac{d}{dt}(\text{lag time}) > 0$ sustained over several minutes, capacity is below arrival rate and adding buffer only postpones the decision.

### Second worked example (hypothetical)

Hypothetical: a fleet-telemetry pipeline ingests 60,000 messages/sec across 60 partitions, and each consumer instance sustains 2,500/sec, so 24 instances balance load exactly and 30 give 25% headroom. A firmware rollout makes 5% of messages carry a diagnostic payload that takes 40× longer to parse. Effective per-instance throughput falls: mean service time rises by a factor $0.95 + 0.05 \times 40 = 2.95$, so capacity per instance drops to roughly 850/sec and the fleet of 30 manages only about 25,400/sec. Backlog grows at about 34,600/sec; after 15 minutes lag is roughly 31 million messages, and lag time at the degraded completion rate exceeds 20 minutes and climbing. The corrective move is not more consumers — the 60-partition ceiling caps useful instances at 60, and even that only reaches about 51,000/sec while hammering the downstream time-series store. Splitting diagnostic payloads onto a separate topic at ingest restores the main path to near 2,500/sec per instance, and the diagnostic topic can lag safely because nobody alerts on it in real time.

### Edge cases and failure analysis

Rebalances create phantom lag: during a consumer-group rebalance, consumption pauses while production continues, so lag spikes that drain on their own; alerting without a rebalance grace period trains operators to ignore alerts. Partition skew is subtler — aggregate lag can look healthy while one hot partition holds 90% of the backlog, and adding consumers does nothing because that partition already has an owner. Per-partition lag time, and especially its maximum, is the honest signal. Committed-offset lag also understates true staleness when consumers fetch eagerly into local buffers: the broker thinks messages are consumed, but they sit in heap, and a crash replays them, so end-to-end event-time age should be sampled from message timestamps, not offsets alone.

### Decision rules

Alert when lag time exceeds half the freshness SLO for 5 minutes, and page when its derivative stays positive after one scale-out step. Keep utilisation $\rho = \lambda / \mu_{\max}$ below about 0.7 in steady state, because queueing delay grows roughly as $\rho/(1-\rho)$ and a system at 0.95 has no room to drain after an incident. Size retention to at least the worst credible consumer outage plus drain time, not to average lag. Grant credits or fetch batches near $\mu d$ plus a small margin, and cap in-memory buffering at a few seconds of throughput. If capacity at the partition ceiling still cannot exceed produce rate by 20%, shed or defer the lowest-value traffic class rather than letting lag choose victims arbitrarily.

### Sources

- [Apache Kafka documentation](https://kafka.apache.org/documentation/)
- [RFC 9113: HTTP/2](https://datatracker.ietf.org/doc/html/rfc9113)

## Cheat sheet
- Lag time = lag messages / consumption rate; alert on time.
- Drain time = backlog / (capacity − produce rate); if capacity ≤ produce rate, it never drains.
- Consumer parallelism ceiling = partition count.
- Bounded buffers with explicit overflow policy; never unbounded queues.
- Retention must exceed worst-case lag or data expires unconsumed.
- Shed low-priority traffic to protect critical flows.

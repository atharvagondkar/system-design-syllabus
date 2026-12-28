---
title: Kafka producer acks, ISR and durability
group: 7 · Async & streaming
order: 150
---
# Kafka producer acks, ISR and durability

> 7.2 Kafka & stream processing · Priority P0

## Definition

Kafka producer acknowledgements (**acks**) control when a produce request is considered successful: `acks=0` never waits, `acks=1` waits for the partition leader to append, `acks=all` (or -1) waits until all in-sync replicas (ISR) have appended. The **ISR** is the set of replicas caught up with the leader within `replica.lag.time.max.ms`. Combined with `min.insync.replicas`, acks=all defines the durability guarantee: a write acknowledged under acks=all with min.insync.replicas=2 survives loss of any one replica without data loss.

## Intuition

Every ack level trades latency and availability against durability. acks=0 is fire-and-forget: fastest, silent loss possible. acks=1 survives producer-side uncertainty but not leader death before replication — the classic acknowledged-but-lost write. acks=all waits for the ISR, so acknowledged writes exist on multiple brokers; its availability depends on ISR size staying at or above min.insync.replicas, meaning the system refuses writes rather than acknowledge them unsafely. That refusal is the feature: durability guarantees require saying no when replicas are insufficient.

## Diagram

```text
Producer --acks=all--> Partition leader --replicate--> ISR followers
                          | ack after all ISR append (min.insync=2, RF=3)
acks=0: fire-and-forget   acks=1: leader only (loss if leader dies)
Idempotent producer: broker dedupes retries by producer id + sequence.
```

## How it works / Formal theory

Leader appends records, followers fetch and append; leader advances the high watermark (HW) to the minimum offset across ISR; consumers only see records up to HW. With acks=all, the leader responds after all ISR members append (bounded by request timeout). If ISR shrinks below min.insync.replicas, produce requests with acks=all fail with NotEnoughReplicasException. Unclean leader election (`unclean.leader.election.enable=true`) allows an out-of-sync replica to become leader after ISR loss, restoring availability at the cost of losing acknowledged writes — disabled by default in modern Kafka for good reason.

```
acks=0:   no response; loss invisible to producer
acks=1:   leader append ack; leader crash before replication -> acknowledged loss
acks=all + min.insync.replicas=2, RF=3:
          survives 1 broker loss with zero acknowledged loss;
          writes rejected when ISR < 2 (availability sacrificed for durability)
Idempotent producer (enable.idempotence=true): producer ID + sequence per partition,
  broker dedupes retries -> no duplicates, ordering preserved across retries
```

Idempotence is enabled by default in modern clients and should stay on; it requires acks=all and bounded in-flight requests internally.

## Worked example (hypothetical)

Hypothetical: a payments event topic, RF=3, min.insync.replicas=2, acks=all, idempotent producers. Steady state produce latency p99 ~15 ms intra-region (leader append plus follower replication). One broker dies: ISR shrinks to 2, writes continue, durability intact. A second broker dies: ISR=1 < min.insync.replicas, producers receive errors and must retry/queue — payments pause rather than risk loss. Contrast a metrics topic with acks=1, min.insync.replicas=1: writes continue through double failures at lower latency, accepting possible loss of seconds of metrics. Same cluster, opposite settings, chosen by data value. The dangerous configuration is the accidental one: acks=all with min.insync.replicas=1, which feels durable but acknowledges writes stored on a single broker whenever ISR shrinks.

## Comparisons & trade-offs

| Setting | Latency | Availability under replica loss | Acknowledged-write loss |
| --- | --- | --- | --- |
| acks=0 | Lowest | Highest | Possible, invisible |
| acks=1 | Low | Continues while leader alive | Possible on leader crash |
| acks=all, min.isr=1 | Medium | Continues with ISR=1 | Possible when ISR shrunk |
| acks=all, min.isr=2, RF=3 | Medium | Rejects writes at ISR<2 | None for 1 broker loss |
| acks=all, min.isr=3, RF=3 | Highest | Rejects writes at any replica loss | None, fragile availability |

## Failure modes & traps

- acks=all with min.insync.replicas=1: durability theatre; single-copy acknowledgements when ISR shrinks.
- Unclean leader election enabled, trading acknowledged data for availability silently.
- Producer retries without idempotence creating duplicates and reordering.
- Request timeout shorter than replication time under load, causing retry storms.
- Assuming acks=all means all replicas (RF) — it means all *in-sync* replicas.

## Interview follow-ups

**Q: Durable Kafka producer config?** A: acks=all, min.insync.replicas=2 with RF=3, idempotent producer enabled, retries with backoff.

**Q: What is the high watermark?** A: Minimum ISR offset; consumers see only records up to HW, so they never read data that could be lost on leader failover.

**Q: ISR shrink causes?** A: Follower lag beyond replica.lag.time.max.ms from GC, disk or network trouble; alert on under-replicated partitions.

**Q: When is acks=1 acceptable?** A: Loss-tolerant telemetry where latency/availability outrank completeness.

**Q: Idempotent producer mechanism?** A: Producer ID plus per-partition sequence numbers; broker dedupes retried batches.

Producer configuration beyond acks decides behaviour under stress: delivery.timeout.ms bounds total retry time, max.in.flight.requests.per.connection interacts with ordering (idempotence makes up to 5 safe), and linger.ms plus batch.size trade latency for throughput. Buffer memory exhaustion under broker outage should surface as explicit producer errors with application-level queueing or shedding, not silent drops or unbounded memory growth. Load testing should include broker-failure scenarios verifying that acks=all producers error visibly rather than losing acknowledged data, and that ISR recovery restores normal latency without manual intervention. These behaviours are configuration, and configuration deserves the same review and testing as code.

Rack awareness completes the durability picture: replicas placed across racks or availability zones ensure one facility failure shrinks ISR by at most one for RF=3, keeping min.insync.replicas=2 satisfiable. Without rack awareness, a single rack loss can take two replicas and halt acks=all writes cluster-wide.

## Deep dive — derivations, edge cases and decision rules

The high watermark is the mechanism that makes acks meaningful: $\mathrm{HW} = \min_{i \in \mathrm{ISR}} \mathrm{LEO}_i$, the minimum log-end offset across in-sync replicas, and consumers may only read up to HW. An `acks=all` produce returns once all ISR members have appended, so its latency is set by the slowest ISR follower — leader append time plus the maximum follower fetch-and-append delay — not the average. This is why one lagging follower inflates produce p99 for the whole partition until it falls out of the ISR after `replica.lag.time.max.ms`. Durability and availability under `min.insync.replicas` $= m$ with replication factor $r$ can be stated exactly: acknowledged writes survive any $m - 1$ replica losses, and writes are accepted only while at least $m$ replicas are in sync. If each replica is independently available with probability $p$, write availability is $P(\text{at least } m \text{ of } r \text{ up})$, which trades directly against the loss guarantee. The idempotent producer closes the retry hole: the broker tracks producer ID and per-partition sequence, rejecting duplicates within its window, so a retried batch after a lost ack is appended once:

$$
\mathrm{HW} = \min_{i \in \mathrm{ISR}} \mathrm{LEO}_i, \qquad
\text{survives } m-1 \text{ losses}, \qquad
A_{\text{write}} = \sum_{k=m}^{r} \binom{r}{k} p^k (1-p)^{r-k}
$$

Second worked example (hypothetical): an orders topic, $r = 3$ across three zones, $m = 2$, `acks=all`, replica availability $p = 0.99$ each. Write availability is $P(k \geq 2) = 3(0.99)^2(0.01) + (0.99)^3 \approx 0.9997$, and acknowledged writes survive one zone loss. Raising $m$ to 3 makes durability survive two losses but availability drops to $(0.99)^3 \approx 0.970$ — nearly 3% of the time writes are rejected, a terrible trade for most systems. Lowering $m$ to 1 keeps `acks=all` latency but acknowledges single-copy writes whenever the ISR shrinks, so the loss window becomes the replication lag at the moment of leader death. Latency sensitivity: intra-zone follower round trips of 1–2 ms give produce p99 around 10–20 ms with batching; stretching replicas across regions with 70 ms round trips pushes `acks=all` latency past 140 ms at p99, which is why cross-region durability is usually asynchronous replication between clusters rather than a stretched ISR. If one follower's disk degrades and its fetch lag grows to 25 seconds against a 30-second `replica.lag.time.max.ms`, it stays in the ISR and every `acks=all` produce waits on it or times out — a slow replica is worse than a dead one until it is expelled.

Edge cases: unclean leader election after total ISR loss restores availability by electing a stale replica, silently discarding acknowledged writes and diverging consumer offsets; the data loss is bounded by how far that replica lagged, which nobody measures during the incident. Producer retries without idempotence duplicate and, with multiple in-flight requests, reorder batches. `delivery.timeout.ms` shorter than a broker failover turns a survivable election into producer errors that applications may drop. Transactions add a further subtlety: aborted transaction markers and `read_committed` consumers mean HW advancement and visibility are not the same thing. Finally, ISR membership is time-based, not offset-based in modern Kafka, so a follower can be in-sync by recency while still missing the last batches — `acks=all` waiting for it is exactly what covers that gap.

Decision rules: default to $r = 3$, $m = 2$, `acks=all`, idempotence on, unclean leader election off; deviate only with a written loss budget. Use `acks=1` or $m = 1$ only for data whose loss is cheaper than write rejection, and say so in the topic's documentation. Alert on ISR shrink events and under-replicated partitions within minutes, because $m = 2$ with ISR already at 2 means the next failure stops writes. Set `replica.lag.time.max.ms` low enough (commonly 10–30 s) that a sick follower leaves the ISR before it destroys produce latency, and set producer `delivery.timeout.ms` comfortably above leader-election time, typically at least 60–120 s for durable topics. Load-test broker kills in staging and verify zero acknowledged loss; durability settings that have never been failure-tested are hypotheses.

### Sources

- [Apache Kafka documentation](https://kafka.apache.org/documentation/)
- [Apache Kafka introduction](https://kafka.apache.org/intro)

## Cheat sheet

- acks=all waits for ISR, not all replicas; pair with min.insync.replicas=2, RF=3.
- Writes rejected below min ISR — durability refusing unsafe acknowledgements.
- Unclean leader election trades acknowledged data for availability; keep disabled.
- Idempotent producer prevents retry duplicates; keep enabled.

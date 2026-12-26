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

## Cheat sheet

- acks=all waits for ISR, not all replicas; pair with min.insync.replicas=2, RF=3.
- Writes rejected below min ISR — durability refusing unsafe acknowledgements.
- Unclean leader election trades acknowledged data for availability; keep disabled.
- Idempotent producer prevents retry duplicates; keep enabled.

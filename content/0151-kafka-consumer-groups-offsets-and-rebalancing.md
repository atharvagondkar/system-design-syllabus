---
title: Kafka consumer groups, offsets and rebalancing
group: 7 · Async & streaming
order: 151
---
# Kafka consumer groups, offsets and rebalancing

> 7.2 Kafka & stream processing · Priority P0

## Definition

A Kafka **consumer group** is a set of consumers cooperatively reading a topic: each partition is assigned to exactly one consumer in the group, so the group collectively processes every record once (at-least-once), while different groups each receive the full stream independently. **Offsets** record each group's progress per partition, committed to the `__consumer_offsets` topic. **Rebalancing** redistributes partitions when consumers join, leave or are declared dead — the mechanism that provides elasticity and fault tolerance, and the source of many operational incidents.

## Intuition

Consumer groups give Kafka both queue semantics (within a group, work divides) and pub-sub semantics (across groups, everyone sees everything), with offsets replacing per-message acknowledgement. The group coordinator assigns partitions; consumers heartbeat to prove liveness; missed heartbeats or poll timeouts trigger rebalance. Rebalancing is where theory meets operations: during eager rebalancing all consumers stop processing, and flapping consumers cause rebalance storms that halt consumption entirely.

## Diagram

```text
Topic P0 P1 P2 P3 --> Consumer group: C1[P0,P1] C2[P2] C3[P3]
  each partition: exactly one consumer per group; offsets committed
  member joins/leaves/dies --> rebalance partitions (pause risk)
KIP-848 (Kafka 4.0 GA): broker-side incremental assignment, opt-in client.
```

## How it works / Formal theory

Assignment strategies: range, round-robin, sticky, and cooperative-sticky (incremental rebalancing — only moving partitions pause, others keep consuming; the modern default recommendation). Key parameters: `session.timeout.ms` (heartbeat liveness, broker-side), `heartbeat.interval.ms`, `max.poll.interval.ms` (maximum time between polls before consumer is considered dead — long processing must respect it or pause partitions), `max.poll.records`.

```
Parallelism ceiling: consumers beyond partition count sit idle
  50 partitions -> at most 50 active consumers per group
Offset commit: auto-commit risks loss/duplicates around crashes;
  manual commit after processing = at-least-once; commit before = at-most-once
Lag = log-end offset - committed offset, per partition; primary consumer health metric
Static membership (group.instance.id): restarts rejoin without triggering rebalance
```

KIP-848's consumer group protocol (GA in Kafka 4.0, broker-side assignment, clients opt in with `group.protocol=consumer` — [Kafka 4.0 upgrade docs](https://kafka.apache.org/40/getting-started/upgrade/)) reduces rebalance disruption.

## Worked example (hypothetical)

Hypothetical: an order-processing group, topic with 60 partitions, 20 consumers each handling 3 partitions at 5,000 records/sec total. A deploy restarts consumers one by one; with eager rebalancing each restart pauses the whole group for seconds, and 20 restarts cause 20 pauses — lag spikes visibly. Cooperative-sticky rebalancing plus static membership reduces each restart's impact to its 3 partitions briefly moving. A consumer with a slow downstream call exceeding max.poll.interval.ms (default 5 minutes) gets evicted, its partitions reassigned, and when it returns it triggers another rebalance — a loop. Fix: bound processing time per poll (smaller max.poll.records), pause/resume partitions during long work, and make processing idempotent because eviction mid-batch guarantees redelivery of uncommitted records.

## Comparisons & trade-offs

| Aspect | Eager rebalancing | Cooperative-sticky | Static membership |
| --- | --- | --- | --- |
| Pause scope | All consumers, all partitions | Only moving partitions | None for known restarts |
| Assignment churn | Full reassignment | Minimal movement | Partitions return to same member |
| Fits | Legacy clients | Modern default | Deploys, rolling restarts |
| Risk | Rebalance storms halt consumption | Slightly slower convergence | Dead member's partitions wait for session timeout |

## Failure modes & traps

- Processing time exceeding max.poll.interval.ms, causing eviction/rebalance loops.
- More consumers than partitions, with idle instances mistaken for capacity.
- Auto-commit offsets before processing completes, losing records on crash.
- Rebalance storms from flapping consumers or aggressive session timeouts.
- No lag monitoring; consumer failure discovered via downstream staleness instead.

## Interview follow-ups

**Q: At-least-once vs at-most-once consumption?** A: Commit offsets after processing for at-least-once (duplicates possible); before processing for at-most-once (loss possible).

**Q: Why do rebalances hurt?** A: Eager protocol revokes all partitions and pauses consumption; frequent membership changes compound into storms.

**Q: Scale consumption beyond partition count?** A: Increase partitions (carefully — key ordering and existing data), or parallelise within consumer with per-key ordering care.

**Q: Static membership benefit?** A: group.instance.id lets a restarting consumer reclaim its partitions without triggering group rebalance.

**Q: Primary consumer health metric?** A: Lag per partition and its trend, plus rebalance frequency and poll-interval violations.

Offset management strategy deserves explicit choice per consumer: commit synchronously after each batch for simplicity, asynchronously for throughput with duplicate tolerance, or transactionally with output production for exactly-once stream processing. Consumer lag alerting should use time-based lag (how old is the next record) alongside record-count lag, because a million small records and a thousand large ones imply very different recovery times. Partition assignment also interacts with key-based state: sticky assignment preserves local caches and state stores across rebalances, which matters greatly for stateful consumers. Finally, group coordinator load and offset-topic health are cluster concerns; thousands of groups committing frequently can bottleneck coordinators if commit intervals are careless.

Consumer deployment practice matters as much as configuration: rolling restarts one instance at a time, waiting for lag to recover between restarts, and avoiding deploys during peak lag. Autoscaling consumers on lag metrics works only up to partition count, beyond which partitions must increase first.

Rebalance behaviour should be load-tested before production: kill consumers under peak throughput, measure lag growth and recovery time, and verify no duplicate-processing assumptions break. Consumer groups that only ever rebalance during incidents are untested exactly where it matters. Static membership, cooperative rebalancing and conservative session timeouts are cheap insurance, but only drills prove the combination works with real processing times, real payload sizes and real downstream latency. Include deploy-time restarts in the drill, since rolling deploys are the most frequent rebalance trigger in practice.

## Cheat sheet

- Group = queue semantics inside, pub-sub across groups; offsets track progress.
- Parallelism capped by partition count; commit after processing for at-least-once.
- Cooperative-sticky + static membership minimise rebalance pain.
- Respect max.poll.interval.ms; monitor lag per partition.

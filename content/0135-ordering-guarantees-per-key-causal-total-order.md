---
title: Ordering guarantees: per-key, causal, total order
group: 6 · Distributed systems theory
order: 135
---
# Ordering guarantees: per-key, causal, total order

> 6.2 Consensus & coordination · Priority P0

## Definition

Ordering guarantees specify the sequence in which operations or messages are observed. **Total order**: all observers see all operations in one identical sequence. **Per-key (partition) order**: operations on the same key are ordered; different keys interleave arbitrarily. **Causal order**: if operation A causally precedes B (B's author had seen A), everyone observes A before B; concurrent operations may order differently per observer. **FIFO order**: messages from one sender arrive in send order. Stronger ordering costs throughput and availability; the design task is choosing the weakest order the product actually needs.

## Intuition

Most systems do not need a global sequence of everything; they need the sequence that protects their invariants. A bank needs order per account, not between unrelated accounts. A chat room needs a shared order per room so everyone reads the same conversation, but rooms are independent. Forcing total order across all keys creates a single sequencing bottleneck — one leader, one partition — whose throughput caps the system and whose failure halts everything.

## Diagram

```text
Per-key order:   key K events --> one partition --> in order
Causal order:    reply after parent, across keys (vector/HLC stamps)
Total order:     single sequence for all (one partition/leader, bottleneck)
No order:        max parallelism, consumer must tolerate any sequence
```

## How it works / Formal theory

Mechanisms: single leader/sequencer assigning sequence numbers (total order, bottleneck); partitioning by key with order within partition (Kafka partitions, Kinesis shards — per-key order, parallel across keys); vector clocks/dependency tracking for causal order without coordination; consensus log for total order with fault tolerance (Raft/Paxos). Ordering interacts with retries: a retried message can arrive after its successor unless producers are idempotent and consumers dedupe by sequence.

```
Total order throughput ceiling: sequencer rate, e.g. 50k-200k ops/sec per leader
Per-key order: throughput scales with partitions; hot key = single-partition ceiling
Causal order: no sequencer; metadata (vectors/dependencies) instead of coordination
Kafka: order guaranteed within a partition only; key choice defines the ordering scope
```

Sequence numbers per key also enable gap detection: a consumer seeing seq 1, 2, 4 knows 3 is missing and can wait, fetch, or proceed with a stated policy.

## Worked example (hypothetical)

Hypothetical: an order-events pipeline, 100,000 events/sec, events per order must apply in sequence (created → paid → shipped). Total order through one partition caps at, say, 20,000/sec — 5x short. Partition by order ID across 50 partitions: each order's events stay ordered, aggregate throughput reaches 100,000/sec with headroom, and consumers process partitions in parallel. The failure mode shifts to hot keys: one celebrity order generating 5,000 events/sec still fits one partition, but a single key at 50,000/sec would saturate it; mitigation is sub-keying where semantics allow, or accepting the cap for that key. Causal order would suffice for a social feed (replies after parents) without any partitioning constraint, at the cost of dependency metadata per event.

## Comparisons & trade-offs

| Guarantee | Scope | Mechanism | Throughput | Fits |
| --- | --- | --- | --- | --- |
| Total order | All operations | Leader/consensus log | Sequencer-bound | Ledgers, config, locks |
| Per-key order | Same key | Partitioning by key | Scales with partitions | Orders, accounts, chat rooms |
| Causal order | Cause before effect | Vectors/dependencies | High, no coordination | Feeds, comments, collaboration |
| FIFO per sender | One producer | Single connection/queue | Per-sender bound | Command streams |
| No order | None | Any | Highest | Metrics, likes, logs |

## Failure modes & traps

- Assuming broker-wide ordering when the guarantee is per-partition; key choice silently defines scope.
- Retries reordering messages: producer retries without idempotence can deliver successors first.
- Parallel consumers processing one key concurrently, breaking per-key order at the application layer.
- Hot-key saturation mistaken for a broker problem; ordering scope makes one partition the ceiling.
- Paying total-order latency/availability costs for data needing only causal or per-key order.

## Interview follow-ups

**Q: How does Kafka ordering work precisely?** A: Order is preserved within a partition; producers key messages so related events share a partition; consumers must not parallelise within a partition carelessly.

**Q: When is total order genuinely required?** A: Single shared state machine semantics: consensus logs, global ledgers, leader election, configuration versions.

**Q: Causal vs per-key order?** A: Per-key orders everything about one entity; causal orders only cause-effect pairs across entities, allowing more concurrency.

**Q: How detect missing messages?** A: Per-key sequence numbers; gaps trigger wait/fetch/alert policies depending on latency budget.

**Q: Ordering and exactly-once interaction?** A: Idempotent producers preserve order across retries within Kafka; consumers still need dedupe for effectively-once effects.

Ordering decisions should be recorded per data flow, because defaults differ by platform and are easy to misremember: SQS standard queues offer best-effort ordering while FIFO queues order per message group; Kafka orders per partition; RabbitMQ orders per queue with single-consumer caveats. A design that assumes ordering the platform does not provide fails intermittently under retries and scaling events — the hardest class of bug to reproduce. Where ordering matters, add sequence numbers and consumer-side gap handling so violations are detected loudly rather than absorbed silently into corrupted state.

Ordering also interacts with schema and versioning: consumers applying events out of order may encounter newer schema versions before older ones, so tolerant readers and explicit event versions are part of ordering design. Documenting the ordering scope on each topic or queue — total, per-key with the key named, causal, or none — prevents consumers from silently assuming stronger guarantees than producers provide.

## Cheat sheet

- Total > per-key > causal/FIFO > none, in strength and in cost.
- Partitioning by key is the standard per-key ordering mechanism; hot keys cap out.
- Causal order needs metadata, not coordination.
- Retries and parallel consumers are where ordering quietly breaks.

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

## Deep dive — derivations, edge cases and decision rules

Ordering guarantees form a lattice of how much concurrency they forbid. Total order serialises everything: one sequence, one bottleneck, throughput capped by the sequencer. Per-key order serialises only within a key, so with $P$ partitions the ceiling is roughly $P$ times the per-partition rate, provided load spreads evenly. Causal order forbids only inversions of cause and effect: if $a \rightarrow b$ in the happens-before relation, no observer sees $b$ before $a$, but concurrent events may appear in any order. The metadata cost differs sharply. A total order needs one sequence number; per-key order needs one per key; causal order needs dependency information — a vector clock of dimension equal to the number of participants, or explicit dependency lists — because "what had the author seen?" must travel with each event.

The throughput derivation for per-key order is a load-balance bound. If key frequencies follow a skewed distribution and the hottest key carries fraction $h$ of traffic $\lambda$, then no partitioning scheme beats the single-partition ceiling for that key:

$$\lambda_{\max} \le \frac{\mu_{\text{partition}}}{h}$$

where $\mu_{\text{partition}}$ is per-partition consumer throughput. Adding partitions helps only until the hot key dominates; after that, ordering scope itself is the limit and must be renegotiated (sub-keys, commutative operations, or accepting the cap).

**Second worked example (hypothetical).** A live-chat platform handles $25{,}000$ messages/sec across rooms; messages within a room must appear in one shared order, rooms are independent — per-key order with room ID as key. With $64$ partitions each sustaining $2{,}000$ messages/sec of consumer work, aggregate capacity is $128{,}000$/sec, ample. But a single viral room generating $6{,}000$ messages/sec exceeds one partition's $2{,}000$/sec: its lag grows by $4{,}000$ messages/sec, reaching $240{,}000$ queued messages after a minute, while other partitions idle. Sensitivity: raising per-partition throughput to $6{,}500$/sec via batching fixes this room but not the next; splitting the room into sub-keys breaks the shared-order requirement unless a merge step re-sequences, reintroducing a sequencer for that room alone. Causal order would not satisfy the product either — two concurrent messages in one room could render in different orders for different viewers, which users perceive as inconsistency. The honest options are a faster per-key path, admission control on mega-rooms, or relaxing the guarantee for rooms above a size threshold, stated explicitly.

There is also a replay dimension: rebuilding a consumer from the log reproduces per-key order only if partitioning by the same key is preserved during reprocessing, and changing partition count mid-stream can split one key's history across partitions, so partition-count changes need a migration plan that drains or dual-writes. Ordering guarantees should therefore be specified together with retention and replay behaviour, not as an isolated broker setting.

Edge cases: retries reorder unless the producer is idempotent or the consumer buffers by sequence number; a gap policy (wait how long for missing sequence $s+1$?) trades latency against completeness and must be decided before incidents. Rebalancing and partition reassignment can deliver a key's events to two consumers concurrently during handover, breaking per-key order at the application layer even though the broker kept its promise. Clock timestamps are not an ordering mechanism: skew makes "sort by timestamp" silently wrong, and hybrid logical clocks only bound the error. Schema evolution interacts too — out-of-order delivery means newer event versions can arrive before older ones, so consumers need tolerant readers.

Decision rules: write the ordering scope on every topic and queue — total, per-key with the key named, causal, FIFO per sender, or none — and review consumer parallelism against it. Size partitions from the hot-key bound $\mu/h$, not from average load; if $h$ exceeds about $5\%$ at target scale, design the hot-key escape hatch early. Use per-key sequence numbers wherever loss or reordering would corrupt state, with gap alerts. Pay for total order only when a single state machine genuinely requires it: consensus logs, global ledgers, configuration versions.

### Sources

- [Apache Kafka documentation](https://kafka.apache.org/documentation/)
- [RabbitMQ documentation](https://www.rabbitmq.com/docs)## Cheat sheet

- Total > per-key > causal/FIFO > none, in strength and in cost.
- Partitioning by key is the standard per-key ordering mechanism; hot keys cap out.
- Causal order needs metadata, not coordination.
- Retries and parallel consumers are where ordering quietly breaks.

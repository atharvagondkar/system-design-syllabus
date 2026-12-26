---
title: CAP theorem, precisely stated
group: 6 · Distributed systems theory
order: 115
---
# CAP theorem, precisely stated

> 6.1 Consistency & CAP · Priority P0

## Definition

The CAP theorem (Brewer, 2000; proved by Gilbert and Lynch, 2002) says a distributed store cannot simultaneously guarantee: **Consistency** meaning linearizability — every read returns the latest completed write, as if one copy existed; **Availability** — every request to a non-failed node gets a non-error response; and **Partition tolerance** — operation continues despite arbitrary message loss or delay between nodes. It constrains behaviour *during* a partition; it is not a permanent pick-two menu.

## Intuition

Two data centres lose connectivity. A client writes `x=2` in A; a client in B reads `x`. If B answers from local state it may say `x=1`, breaking linearizability. If B refuses or waits, it breaks availability. B cannot distinguish "A crashed" from "link down" from "A is slow", and that indistinguishability drives the proof. Partition tolerance is not optional in any system whose nodes can lose contact; the real choice is what to sacrifice while partitioned.

## Diagram

```text
Partition happens (network splits A | B):
  CP: refuse writes/reads on minority side -> consistency kept
  AP: serve both sides, reconcile later   -> availability kept
CAP: under partition, choose C or A. No partition: both possible.
'CA' assumes partitions away; real networks partition.
```

## How it works / Formal theory

Suppose G1 and G2 are partitioned and a write `v1` completes on G1. A read on G2 must return `v1` for linearizability, yet G2's state is identical to an execution where the write never happened and returning `v0` is correct. No algorithm can return `v1` in the first execution and `v0` in the second, because G2 cannot tell them apart. Hence C or A must yield.

```
During a partition, per operation:
  CP: reject/block if no quorum reachable  -> keep linearizability
  AP: answer locally                        -> keep availability, allow staleness
  CA: only if partitions assumed impossible (effectively single node)
```

Precision points: CAP's C is linearizability, not ACID consistency or eventual consistency. CAP's A is stronger than an uptime SLO — a system rejecting writes on the minority side is CP even at 99.99% uptime. CAP says nothing about latency without a partition (that is PACELC). The choice can differ per operation on the same cluster: CP for balances, AP for profile reads.

A common refinement is that partitions are not binary events with a clean start: links degrade, packets drop at 5%, then 50%, then fully, and different node pairs disagree about reachability. Systems therefore detect partitions indirectly through missed heartbeats and quorum loss, and the CP/AP choice manifests as timeout and quorum configuration rather than a labelled switch. This also explains why CAP is best read as a bound, not a design: it tells you a guarantee must break somewhere, while engineering decides where, for how long, and how visibly. Bounded-staleness and session guarantees, quorum reads for some operations and local reads for others, and anti-entropy after healing are all ways of choosing the breakage point deliberately instead of discovering it in an incident.

It is also worth separating CAP from the older ACID-versus-BASE framing. BASE (basically available, soft state, eventually consistent) describes a family of AP-leaning designs, but CAP itself does not require eventual consistency on the AP side — causal consistency is AP-compatible and much stronger — nor does CP require full ACID transactions. Naming the exact guarantee (linearizable reads, causal order, read-your-writes) communicates more than either acronym, and interviewers reward candidates who replace labels with the specific anomaly they are preventing or accepting.

## Worked example (hypothetical)

Hypothetical: a ledger in three regions uses quorum writes (2 of 3). A fibre cut isolates region C, holding 20% of traffic. C cannot form a quorum, so it rejects ledger writes: 20% of attempts fail or reroute, but regions never disagree on a balance, so no double-spend reconciliation follows. The product catalogue on the same infrastructure is AP: C keeps serving prices minutes stale. If 1,000,000 reads occur in a 30-minute partition and 0.1% involve a changed price, about 1,000 reads show a stale price — a support issue, not created money. Same partition, opposite correct answers, because staleness costs differ by data type.

## Comparisons & trade-offs

| Behaviour | During partition | Examples | Price |
| --- | --- | --- | --- |
| CP | Minority rejects/blocks | etcd, ZooKeeper, Spanner | Errors on minority side |
| AP | Both sides answer, may diverge | Dynamo-style, Cassandra at ONE | Staleness/conflicts to reconcile |
| "CA" | Assumes no partition | Single-node Postgres | Partition becomes outage/split-brain |
| Mixed | Per-operation CP/AP | Tunable-consistency stores | Operational complexity |

## Failure modes & traps

- Claiming "CA" for a multi-region system: you have silently chosen unavailability or inconsistency during partitions.
- Equating CAP consistency with ACID consistency.
- Treating availability as an SLO percentage rather than every-node-answers.
- Ignoring that timeouts create effective partitions: a slow node is indistinguishable from a partitioned one.
- Assuming the choice is global and permanent rather than per operation.

## Interview follow-ups

**Q: Relevant inside one data centre?** A: Yes — a switch failure partitions racks. Single-DC systems that fail over rather than diverge are behaving CP.

**Q: Can one system be both CP and AP?** A: Per operation, yes: quorum reads at checkout, local reads for recommendations. The theorem binds each operation's guarantee.

**Q: Does CAP forbid strong consistency plus high availability normally?** A: No. Without a partition both are possible; you pay coordination latency, which PACELC covers.

**Q: What happens on the majority side of a CP system?** A: It serves normally with a quorum; only the minority loses availability — hence odd replica counts (3, 5).

**Q: How choose CP vs AP?** A: Price both errors: rejected requests versus acting on stale/divergent data plus reconciliation.

In design reviews, state the partition behaviour explicitly for each critical operation: what the minority side returns, what error the client sees, whether retries can amplify load against the surviving quorum, and how divergence (if any) is detected and repaired after healing. Teams that cannot answer those four questions have not actually made a CAP decision, whatever label is on the architecture diagram. Testing matters too: fault-injection that drops inter-region traffic in staging reveals whether timeouts, quorum settings and client retry policies produce the intended CP or AP behaviour or an accidental third outcome such as cascading unavailability on both sides.

## Cheat sheet

- At most two of linearizability, every-node-answers, partition tolerance — during a partition.
- Proof core: crash, delay and partition are indistinguishable.
- CP: etcd/ZooKeeper/Raft stores. AP: Dynamo, Cassandra at low levels.
- "CA" across a network is a category error. Latency without partitions → PACELC.

---
title: Two-phase commit (2PC) and its blocking problem
group: 6 · Distributed systems theory
order: 131
---
# Two-phase commit (2PC) and its blocking problem

> 6.2 Consensus & coordination · Priority P0

## Definition

Two-phase commit (2PC) is an atomic commitment protocol ensuring all participants in a distributed transaction either commit or abort together. A coordinator runs Phase 1 (prepare): each participant votes yes (promising it can commit, having written redo/undo to durable log) or no. Phase 2: if all voted yes, the coordinator records commit and tells everyone to commit; any no vote or timeout means abort everywhere. XA transactions in databases and message brokers are the classic implementation.

## Intuition

2PC separates the decision from its execution. In prepare, participants give up autonomy: having voted yes, a participant must be able to commit even after crashing, and must wait for the coordinator's decision. That surrender is what makes atomicity possible — and what makes the protocol block. If the coordinator dies after collecting yes votes but before announcing the decision, participants hold locks, unable to commit or abort safely, because either choice might contradict the coordinator's recorded decision.

## Diagram

```text
Coordinator --prepare--> Participant A, B (vote yes, locks held)
Coordinator --commit---> A, B apply; --abort--> A, B roll back
Coordinator dies after prepare: participants block, holding locks
Fix: replicate coordinator via consensus (Spanner-style), or sagas.
```

## How it works / Formal theory

```
Phase 1: Coordinator -> Prepare -> all participants
         Participant: write prepare record to WAL, hold locks, vote Yes/No
Phase 2: All Yes -> Coordinator logs COMMIT, sends Commit to all
         Any No/timeout -> Coordinator logs ABORT, sends Abort
         Participants apply, release locks, ack; coordinator forgets after all ack
Blocking window: participant voted Yes, coordinator unreachable
  -> participant cannot decide alone (in-doubt transaction)
```

Presumed-abort/presumed-commit optimisations reduce logging. Three-phase commit adds a pre-commit phase to avoid blocking, but assumes bounded message delay and does not survive partitions — which is why industry largely chose consensus (Paxos/Raft-replicated coordinators, e.g. Spanner's Paxos groups per shard) or sagas instead. Modern distributed databases run 2PC with the coordinator state itself replicated via consensus, removing the single-coordinator blocking point at the cost of consensus latency per transaction.

## Worked example (hypothetical)

Hypothetical: a transfer across two bank shards, 2PC with coordinator. Both shards prepare in 5 ms, locking the accounts; coordinator logs commit and broadcasts; total latency ~15 ms versus ~5 ms for a single-shard transaction — three round trips and two fsyncs instead of one. Now the coordinator crashes after both shards vote yes but before sending commit. Both accounts stay locked; other transactions touching them queue or time out. If the coordinator recovers in 60 seconds with its log intact, it resends commit and locks clear. If its disk is lost, operators must manually resolve in-doubt transactions, risking inconsistency if they guess wrong. At 1,000 such transactions/sec, even a 0.1% coordinator-failure rate creates a steady trickle of blocked transactions holding locks.

## Comparisons & trade-offs

| Approach | Atomicity | Blocking risk | Latency | Fits |
| --- | --- | --- | --- | --- |
| Classic 2PC/XA | Full ACID across participants | Coordinator failure blocks | 2 phases + fsyncs | Same-datacentre XA resources |
| 2PC + consensus coordinator | Full | Majority failure only | Consensus per phase | Spanner, distributed SQL |
| Saga | Eventual, compensations | None | Async steps | Cross-service business flows |
| Single-shard design | Local ACID | None | Lowest | When data can be co-located |

## Failure modes & traps

- In-doubt transactions holding locks during coordinator outage, cascading into timeouts elsewhere.
- Heuristic decisions: an operator or timeout forcing commit/abort on one participant, breaking atomicity.
- Holding locks across the prepare phase serialises contended rows for the full protocol duration.
- Assuming 2PC across organisations/internet is viable; latency and failure independence make it fragile.
- Forgetting participants must persist prepare records before voting yes.

## Interview follow-ups

**Q: Why does 2PC block?** A: After voting yes, a participant cannot unilaterally abort (coordinator may have committed) or commit (coordinator may have aborted); without the coordinator it must wait.

**Q: How does Spanner avoid the blocking problem?** A: Each shard is a Paxos group and transaction coordination state is consensus-replicated, so coordinator failure is just leader failover.

**Q: 2PC vs Paxos?** A: Paxos agrees on a value despite proposer failure; 2PC's coordinator is a single point whose failure after prepare blocks participants.

**Q: When is XA still reasonable?** A: Within one datacentre across a database and broker under one administration, with modest transaction rates.

**Q: What do you use across microservices instead?** A: Sagas with compensations, outbox-based event publication, and idempotent consumers.

The presumed-abort and presumed-commit optimisations, plus read-only transaction shortcuts, show how much engineering XA implementations invested in reducing 2PC's logging and latency. Yet the structural issues remained: locks held across phases, coordinator dependence, and poor fit with independently operated services. That history is why modern guidance is so consistent — use 2PC inside a boundary you control (one database cluster, one vendor's stack, consensus-replicated coordinators), and use sagas with compensations across service and organisational boundaries. In interviews, naming the boundary you would draw, and what crosses it, demonstrates more judgement than reciting the protocol phases alone.

Heuristic resolution procedures deserve a written runbook before they are needed: how to list in-doubt transactions, who may force commit or abort, and how downstream reconciliation detects a wrong guess. Organisations that improvise during an incident tend to force-commit for availability and discover inconsistencies during audit. The runbook is part of the cost of choosing 2PC, alongside coordinator high availability and lock-timeout tuning.

## Deep dive — derivations, edge cases and decision rules

Atomic commitment is a consensus problem disguised as a database feature. Let $n$ participants each end in state $d_i \in \{\text{commit}, \text{abort}\}$. Safety requires agreement, $d_i = d_j$ for all $i,j$, and validity: commit is allowed only if every participant voted yes. The prepare vote is the crux: voting yes converts a participant's local choice into a promise, because its redo and undo records are durable before the vote leaves the machine. After that point its decision function no longer depends on local state alone; it is $d_i = D$, where $D$ is the coordinator's logged decision. If the coordinator is unreachable and $D$ is unknown, both guesses are unsafe: aborting risks contradicting a logged commit, committing risks contradicting a logged abort. That is the blocking proof in one line — no timeout, however long, distinguishes a crashed coordinator from a slow one in an asynchronous network, so termination cannot be guaranteed without extra information.

The latency cost follows from the message pattern. With round-trip time $r$, durable-write cost $f$ at participants and coordinator, and lock-hold time $H$, a lower bound is roughly

$$L_{2PC} \approx 2r + 2f, \qquad H \approx r + f + t_{\text{decide}}$$

because prepare must be forced to disk before voting, and the coordinator's decision must be forced before broadcasting. Lock hold time, not raw latency, is usually the throughput killer: by Little's law, if conflicting transactions arrive at rate $\lambda$ on a hot row and each holds it for $H$, contention becomes severe as $\lambda H$ approaches 1. Presumed-abort logging shaves one coordinator force on the abort path, and read-only participants can vote "read-only" and leave the protocol early, but neither changes the blocking structure.

**Second worked example (hypothetical).** Consider an XA transaction spanning an order database and a message broker in one datacentre, $r = 0.6$ ms, $f = 1.5$ ms on NVMe with group commit disabled. Then $L_{2PC} \approx 2(0.6) + 2(1.5) = 4.2$ ms, versus about $2.1$ ms for a local transaction — acceptable. The sensitivity is in $H \approx 2.7$ ms: a flash-sale SKU row updated by $300$ transactions/sec gives $\lambda H = 0.81$, so queueing delay on that row explodes even though average latency looks fine. Halving $f$ via group commit (batching forces over a 1 ms window) cuts $H$ to about $1.95$ ms and $\lambda H$ to $0.59$, at the price of adding up to 1 ms wait to uncontended transactions. If the coordinator process has a mean time between failures of 30 days and recovery takes 90 seconds, expected blocked time is $90$ s per month; at $2{,}000$ transactions/sec that is up to $180{,}000$ transactions arriving while in-doubt locks may block the rows they need — which is why coordinator recovery time, not failure probability alone, belongs in the design review.

Edge cases cluster around partial knowledge. A participant that crashes before voting can safely abort on recovery, because it never promised anything; one that crashes after voting yes must recover its prepare record and ask the coordinator. A coordinator that crashes after logging commit but before sending it is safe only if its log survives — losing that disk converts a liveness problem into a correctness gamble requiring heuristic resolution and later reconciliation. Participants that never receive the decision because of a partition block even though the coordinator is healthy elsewhere. Read-only optimisation has a subtle failure: a participant that read data later modified by the same transaction's other branch must not claim read-only status.

Decision rules: use classic 2PC only inside one administrative boundary with $r$ under roughly $2$ ms and participant count small (2–4); above that, or across regions where $r > 20$ ms inflates $H$ past contention limits, prefer consensus-replicated coordinators or sagas. Keep $\lambda H < 0.5$ on the hottest row, measured, not assumed. Set in-doubt alerting at tens of seconds, rehearse heuristic resolution, and never let an automatic timeout force a unilateral decision on a yes-voter. If participants cannot be forced to persist prepare records before voting, the protocol you have is not 2PC at all.

### Sources

- [PostgreSQL prepared transactions documentation](https://www.postgresql.org/docs/current/two-phase.html)
- [MySQL XA transactions documentation](https://dev.mysql.com/doc/refman/8.0/en/xa.html)## Cheat sheet

- Prepare (vote + durable promise), then commit/abort broadcast.
- Yes-voters surrender autonomy; coordinator failure ⇒ in-doubt, locked, blocked.
- Consensus-replicated coordinators fix blocking at consensus latency cost.
- Across services, prefer sagas; co-locate data to avoid the problem.

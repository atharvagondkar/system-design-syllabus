---
title: Distributed transactions across shards (Percolator/Spanner)
group: 6 · Distributed systems theory
order: 137
---
# Distributed transactions across shards (Percolator/Spanner)

> 6.2 Consensus & coordination · Priority P2

## Definition

Distributed transactions across shards provide ACID semantics for data partitioned over many machines. Two landmark designs: **Percolator** (Google, 2010), built on Bigtable, uses snapshot isolation with a timestamp oracle, lock columns and lazy cleanup, powering incremental indexing. **Spanner** (Google, 2012) shards data into Paxos groups, runs two-phase commit across groups with consensus-replicated coordinators, and uses TrueTime — GPS/atomic-clock-backed time with bounded uncertainty — to assign commit timestamps guaranteeing external consistency (strict serializability) globally.

## Intuition

Single-shard transactions are easy; the difficulty is atomicity and ordering across shards without a global lock. Percolator's answer: multi-version data plus a central timestamp service, letting transactions read a consistent snapshot and detect write conflicts at commit, accepting that crashed transactions leave locks others must clean up. Spanner's answer: make every shard consensus-replicated so coordinators never truly die, and make clocks trustworthy enough — with quantified uncertainty — that timestamp order can stand in for real-time order.

## Diagram

```text
Txn spans shards: coordinator + 2PC across Paxos/Raft groups
  Percolator: snapshot isolation, timestamp oracle, lock columns
  Spanner: strict serializability, TrueTime commit-wait, wound-wait
  CockroachDB: serializable, HLC + uncertainty windows, Raft ranges
Cost: cross-shard latency, aborts under contention; keep txns short.
```

## How it works / Formal theory

Percolator: each row has data, lock and write columns with timestamps. A transaction gets start timestamp from the oracle, reads snapshot as of that time, buffers writes, then prewrites: locks rows and writes data at start timestamp. It commits by writing the primary lock row's commit record at a commit timestamp; secondaries are committed lazily by readers or cleanup. Conflicts abort. Snapshot isolation, not serializability — write skew possible.

Spanner: data in Paxos groups (shards); read-write transactions use wound-wait locking within groups and 2PC across groups, coordinator group replicated by Paxos. Commit timestamp chosen after TrueTime uncertainty interval passes (commit-wait, typically a few ms), ensuring any later transaction gets a higher timestamp: external consistency. Read-only transactions read at a timestamp from any replica without locking.

```
Percolator: snapshot isolation, timestamp oracle, primary-row commit, lazy cleanup
Spanner:    strict serializability, Paxos per shard + 2PC across shards,
            TrueTime uncertainty epsilon ~1-7 ms, commit-wait ~2*epsilon
Cost: cross-shard write latency = Paxos round trips + 2PC phases + commit-wait
      (tens of ms cross-region); single-shard transactions much cheaper
```

CockroachDB (hybrid logical clocks instead of TrueTime) and FoundationDB (centralised sequencing, deterministic commit) are the other reference designs.

## Worked example (hypothetical)

Hypothetical: a global inventory system, shards per region, transfers between regions must be atomic. Single-region transactions (95% of traffic) commit within one Paxos group in ~5–10 ms. Cross-region transfers (5%) run 2PC across two groups: prepare both, commit both, plus commit-wait — 80–150 ms, and they hold locks on both shards for that duration, so hot SKUs contend. Design response: shard by warehouse so most transfers are intra-shard, batch cross-region rebalancing asynchronously via sagas where atomicity is not strictly needed, and reserve distributed transactions for the genuinely atomic minority. The lesson generalises: distributed transactions are a scarce resource to spend deliberately, with data placement doing most of the work.

## Comparisons & trade-offs

| System | Isolation | Time mechanism | Coordinator failure | Notes |
| --- | --- | --- | --- | --- |
| Percolator | Snapshot isolation | Timestamp oracle | Lazy lock cleanup by others | On Bigtable; incremental processing |
| Spanner | Strict serializability | TrueTime + commit-wait | Paxos-replicated, failover | Global SQL, external consistency |
| CockroachDB | Serializable (timestamp-based) | Hybrid logical clocks | Raft-replicated ranges | No special hardware; uncertainty windows |
| FoundationDB | Strict serializability | Central sequencer/grv proxies | Replicated control plane | Deterministic simulation testing |
| Saga | None (compensations) | N/A | Orchestrator state | Cross-service, visible intermediates |

## Failure modes & traps

- Assuming distributed transactions scale like single-shard ones; cross-shard latency and lock hold time dominate.
- Hot rows/shards serialising through lock contention and wound-wait aborts.
- Percolator-style lock cleanup delays when transaction owners crash, stalling readers.
- Clock uncertainty underestimated: TrueTime/HLC guarantees depend on disciplined time infrastructure.
- Using distributed transactions where shard-local design or sagas would suffice.

## Interview follow-ups

**Q: Percolator vs Spanner isolation?** A: Snapshot isolation versus strict serializability; Spanner additionally guarantees external consistency via TrueTime commit-wait.

**Q: Why does Spanner wait before committing?** A: Commit-wait ensures the commit timestamp is definitely in the past despite clock uncertainty, so later transactions order after it.

**Q: How avoid distributed transactions?** A: Shard so transactions are single-shard (entity-group design), denormalise, or use sagas for cross-boundary flows.

**Q: What replaces TrueTime in CockroachDB?** A: Hybrid logical clocks with uncertainty intervals; reads may restart if they encounter values in the uncertainty window.

**Q: When are cross-shard transactions worth it?** A: Financial/inventory invariants spanning shards at moderate rates, where compensation-based sagas cannot express the invariant.

The operational profile of distributed transactions also shapes capacity planning: lock hold times multiply with cross-shard latency, so throughput on contended keys collapses long before CPU saturates, and abort rates rise nonlinearly under contention. Systems therefore expose transaction statistics — abort reasons, lock wait time, cross-shard fraction — as first-class metrics. Schema and key design reviews should ask what fraction of transactions will cross shards at projected scale, because a design that is 5% cross-shard at launch can become 50% as data grows and access patterns shift, quietly converting a fast system into a lock-bound one.

## Cheat sheet

- Percolator: snapshot isolation, timestamp oracle, lock columns, lazy cleanup.
- Spanner: Paxos shards + 2PC + TrueTime commit-wait = strict serializability.
- Cross-shard transactions cost latency and lock time; design placement to minimise them.
- Alternatives: entity-group sharding, sagas, HLC-based designs (CockroachDB).

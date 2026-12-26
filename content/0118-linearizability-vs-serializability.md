---
title: Linearizability vs serializability
group: 6 · Distributed systems theory
order: 118
---
# Linearizability vs serializability

> 6.1 Consistency & CAP · Priority P1

## Definition

**Linearizability** is a property of operations on replicated objects: each operation appears to take effect atomically at some instant between invocation and response, equivalent to a sequential execution respecting real-time order. **Serializability** is a database transaction-isolation property: concurrent transactions execute equivalently to some serial order of those transactions, with no requirement that the order respect real time. One is about recency of individual operations, the other about atomicity of transaction groups. **Strict serializability** is both together.

## Intuition

Linearizability is the single-shared-notebook illusion: if my write finished before your read began, you see it. Serializability is the transactions-don't-interleave illusion: debit-A-credit-B appears atomic relative to other transactions, but a transaction committed a minute ago may be serialised after one that started later, so the database can present an internally consistent yet old state. Hence a serializable database with async replicas can serve stale reads: isolation intact, recency absent.

## Diagram

```text
Linearizability: single-object ops appear in real-time order
  write x=2 completes -> later read must see 2 (or newer)
Serializability: multi-object txn equivalent to some serial order
  (order may differ from real time: not strict/externally consistent)
Strict serializability = both. Spanner claims it; many DBs do not.
```

## How it works / Formal theory

Linearizability (Herlihy–Wing, 1990) is a local property — per-object histories compose for free. Serializability is global: an execution is conflict-serializable iff its precedence graph is acyclic. Neither implies the other:

```
Linearizable, not serializable (write skew):
  T1: read x=0, write y=1    T2: read y=1, write x=1
  Each op atomic and real-time ordered; no serial order explains both reads.

Serializable, not linearizable:
  T1 writes x=1, commits t=10. T2 starts t=20 on a lagging replica, reads x=0.
  Serial order T2-before-T1 is legal; linearizability forbids it.
```

Strict serializability (Spanner's "external consistency") requires the serial order to respect real-time commit order. Snapshot isolation is neither property: it permits write skew and its snapshot reads are deliberately stale.

The distinction also explains database marketing that otherwise sounds contradictory. A distributed database can honestly advertise serializable transactions while its read replicas serve stale data, and a key-value store can offer linearizable single-key operations while multi-key invariants race. When evaluating a system, ask three separate questions: are single operations linearizable, are multi-operation transactions serializable, and does the serial order respect real time? The answers map to different mechanisms — consensus or quorum intersection for the first, locking/SSI/deterministic ordering for the second, and clock discipline such as TrueTime or hybrid logical clocks with commit-wait for the third.

Performance follows the same split. Linearizability forces coordination into the read path unless a leader lease or read-index mechanism amortises it. Serializability costs contention-dependent aborts or locking, mostly on write-heavy overlapping transactions. Strict serializability adds global commit ordering, which is why its systems invest heavily in clock synchronisation and placement. Paying for all three when the workload needs one is a common and expensive over-specification.

## Worked example (hypothetical)

Hypothetical: two doctors on call, invariant "at least one on call". Each transaction reads on-call count (=2), then sets itself off call. Under snapshot isolation both read 2, write different rows, both commit — nobody on call. The store may be perfectly linearizable per row; what is missing is serializability across rows. Fixes: serializable isolation (SSI aborts one), a shared counter row both write (creating a write-write conflict), or a database-enforced constraint. Contrast the password case: a committed password change, then a login check on a lagging replica reads the old hash and rejects the new password. Transactions were serializable; the missing property is linearizability, or at least read-your-writes, on that read path.

## Comparisons & trade-offs

| Property | Scope | Real-time order | Prevents | Implemented by |
| --- | --- | --- | --- | --- |
| Linearizability | Operations | Yes | Stale reads | Consensus, quorum intersection |
| Serializability | Transactions | No | Write skew, phantoms | 2PL, SSI, deterministic ordering |
| Strict serializability | Transactions | Yes | Both | Spanner, FoundationDB |
| Snapshot isolation | Transactions | No | Read skew, lost update | MVCC snapshots |

## Failure modes & traps

- Saying "strong consistency" when you mean one specific property; name it.
- Assuming a serializable database gives fresh replica reads — it does not.
- Assuming linearizable key-value ops make multi-key invariants safe — write skew survives.
- Calling snapshot isolation serializable; the classic trap.
- Paying strict-serializability global coordination when only one property is needed.

## Interview follow-ups

**Q: Which property does a distributed lock need?** A: Linearizability on the lock object (atomic compare-and-swap); serializability is irrelevant for one key.

**Q: A bank transfer?** A: Serializability for atomic debit/credit; strict serializability if later-started transactions must observe it.

**Q: Postgres SERIALIZABLE on one node?** A: SSI gives true serializability, and single-node reads are current, so effectively strict for committed data.

**Q: How does Spanner claim external consistency?** A: TrueTime bounds clock uncertainty; commit-wait makes commit timestamps respect real-time order across Paxos groups.

**Q: Why does linearizability compose but serializability not localise?** A: Linearizability is defined per object; serializability is a property of the whole transaction history.

A quick diagnostic when a bug report arrives: if a single value was stale, suspect linearizability or session guarantees; if two values were individually fresh but jointly impossible, suspect serializability. That split directs debugging toward replication lag and read routing in the first case, and toward isolation level and transaction boundaries in the second. Many production incidents waste hours because the team strengthens the wrong property — adding quorum reads to fix write skew, or raising isolation to fix stale replica reads — neither of which addresses the actual anomaly.

## Cheat sheet

- Linearizability = recency of operations, real-time order.
- Serializability = some serial transaction order, no recency promise.
- Strict = both (Spanner, FoundationDB). Snapshot isolation ≠ serializable.
- Locks need linearizability; multi-row invariants need serializability.

---
title: Transaction isolation levels and anomalies
group: 5 · Databases
order: 86
---
# Transaction isolation levels and anomalies

> 5.1 Relational internals · Priority P0
## Definition

Transaction isolation levels define which interference anomalies concurrent transactions may exhibit. The classic anomalies are: dirty read (reading another transaction's uncommitted change), non-repeatable read (re-reading a row and finding it changed by a committed transaction), phantom read (re-running a predicate query and finding new matching rows), and write skew (two transactions read overlapping data, write disjoint rows, and jointly violate an invariant). The SQL standard's levels — read uncommitted, read committed, repeatable read, serializable — are defined by which anomalies they forbid, though real engines' implementations and exact guarantees differ from the textbook table.

## Intuition

Isolation is about how much of other people's in-progress work you are allowed to see and be affected by. At the weakest end you see half-finished edits that might be rolled back — like reading a document while someone is mid-sentence deleting a paragraph. At the strongest end, concurrent transactions behave as if they ran one after another in some order, which is easy to reason about but costs concurrency, aborts, or both. Every level in between is a negotiated settlement: permit some anomalies that most applications tolerate, in exchange for fewer locks, fewer aborts, and higher throughput.

## Diagram

```text
Read committed:   stmt snapshot; no dirty reads; reads can change
Repeatable read:  txn snapshot; same reads; write skew possible*
Serializable:     equivalent to some serial order; aborts/retries
*engine-dependent (SSI/locking). Pick weakest level that is correct.
```

## How it works

**The standard ladder** (anomalies permitted):

| Level | Dirty read | Non-repeatable | Phantom | Write skew |
|---|---|---|---|---|
| Read uncommitted | yes | yes | yes | yes |
| Read committed | no | yes | yes | yes |
| Repeatable read | no | no | (engine-dependent) | yes |
| Serializable | no | no | no | no |

**Read committed** (Postgres, Oracle default): each statement sees data committed as of statement start. No dirty reads, but two statements in one transaction can see different worlds — the classic bug is checking a balance in one statement and acting on it in the next while a concurrent transaction changes it. Row locks taken by `SELECT ... FOR UPDATE` or updates are held to transaction end, which is how you build safe read-modify-write on top of it.

**Repeatable read / snapshot isolation:** the transaction reads from a snapshot as of its start (Postgres repeatable read is snapshot isolation; InnoDB repeatable read uses MVCC snapshots plus gap locks for locking reads). Reads are stable within the transaction. But write skew survives: two doctors both check "at least two on call", both go off call, invariant broken — because they wrote different rows, no write-write conflict occurred. First-committer-wins detects write-write conflicts on the same row and aborts one transaction.

**Serializable** guarantees equivalence to some serial order. Implementations: strict two-phase locking (holds read locks, prone to contention/deadlocks), or Serializable Snapshot Isolation (SSI, Postgres) which runs snapshot isolation but tracks dangerous read-write dependency patterns and aborts a transaction when a cycle threatens. SSI aborts are the price: applications must retry serialization failures, and under high contention abort rates can climb.

**Anomaly precision.** Lost update — two transactions read a value, both write back incremented versions, one increment vanishes — is prevented by locking reads, atomic updates (`SET x = x + 1`), or snapshot isolation's write-write conflict detection. Read skew — reading two related rows at different times and seeing an inconsistent pair — is prevented by snapshot reads. Naming the exact anomaly your design must prevent, then picking the weakest level (or explicit locking) that prevents it, is the interview skill.

```
-- write skew under snapshot isolation:
-- invariant: at least one doctor on call
T1: SELECT count(*) FROM doctors WHERE on_call;  -- 2
T2: SELECT count(*) FROM doctors WHERE on_call;  -- 2
T1: UPDATE doctors SET on_call=false WHERE id=1; COMMIT;
T2: UPDATE doctors SET on_call=false WHERE id=2; COMMIT;  -- 0 on call!
-- fixes: serializable, or lock a common row, or constraint/materialised counter
```

## Worked example (hypothetical)

Hypothetical: a wallet service at read committed runs `SELECT balance` (sees 100), checks in application code that a 80-unit withdrawal is affordable, then `UPDATE ... SET balance = balance - 80`. Two concurrent withdrawals of 80 both pass the check against the same snapshot of 100 and both debit: balance −60. Fixes in increasing strength: (1) single conditional atomic update `... WHERE balance >= 80` and check rowcount — the row lock serialises contenders and the second update re-evaluates against the new balance in Postgres read committed; (2) `SELECT ... FOR UPDATE` then check then update, holding the row lock across the decision; (3) serializable isolation with retry on abort. Option 1 is usually best: one statement, no retry loop, minimal lock hold time. The lesson generalises — push the invariant check into the atomic write where possible instead of raising isolation globally.

## Comparisons & trade-offs

| Level | Typical engine default | Concurrency cost | Main residual risk |
|---|---|---|---|
| Read committed | Postgres, Oracle | Low | Non-repeatable reads, check-then-act races |
| Repeatable read / SI | MySQL InnoDB | Low–medium, some aborts | Write skew |
| Serializable (SSI) | opt-in in Postgres | Abort + retry under contention | Retry storms if unhandled |
| Serializable (2PL) | SQL Server serializable | Lock contention, deadlocks | Throughput collapse on hot rows |

## Failure modes & traps

- **Check-then-act at read committed** without locking or conditional updates — the most common real-world isolation bug.
- **Assuming repeatable read prevents write skew:** it does not; snapshot isolation explicitly permits it.
- **Not retrying serialization failures:** serializable/SSI and snapshot write conflicts require whole-transaction retry logic, ideally with backoff and idempotency care.
- **Raising isolation globally** to fix one hot path, paying abort/lock costs everywhere; prefer targeted locking or atomic updates.
- **Long transactions at any level** pin snapshots, block vacuum/GC, and widen conflict windows.
- **Trusting the textbook table over engine docs:** e.g. InnoDB repeatable read prevents phantoms for locking reads via gap locks, unlike pure snapshot isolation.

## Interview follow-ups

**Q: Dirty vs non-repeatable vs phantom?** A: Dirty reads uncommitted data; non-repeatable re-reads a changed row; phantom re-runs a predicate and sees new rows. Each level up forbids one more.

**Q: What is write skew and which levels allow it?** A: Two transactions read overlapping state, write disjoint rows, jointly break an invariant; allowed by everything below serializable, including snapshot isolation.

**Q: How do you make check-then-act safe at read committed?** A: Conditional atomic update with rowcount check, or SELECT FOR UPDATE to hold the row lock across the decision.

**Q: Cost of serializable?** A: Aborts requiring retries (SSI) or lock contention/deadlocks (2PL); fine for correctness-critical paths, wasteful as a blanket default.

**Q: Lost update — how prevented?** A: Atomic increment in SQL, locking read, optimistic version check, or snapshot isolation's write-write conflict abort.

## Cheat sheet

- Ladder: read committed → repeatable read/SI → serializable; name anomalies, not just levels.
- Snapshot isolation still allows write skew; only serializable forbids it.
- Prefer conditional atomic updates / FOR UPDATE over global isolation raises.
- Serializable and SI write conflicts demand retry logic.

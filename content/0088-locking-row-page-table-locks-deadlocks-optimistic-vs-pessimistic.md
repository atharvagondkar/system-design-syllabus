---
title: Locking: row/page/table locks, deadlocks, optimistic vs pessimistic
group: 5 · Databases
order: 88
---
# Locking: row/page/table locks, deadlocks, optimistic vs pessimistic

> 5.1 Relational internals · Priority P1
## Definition

Locking is the concurrency-control mechanism that grants transactions exclusive or shared access to data items — rows, pages, or whole tables — for a duration, so conflicting operations serialise instead of corrupting each other. Pessimistic concurrency assumes conflicts are likely and locks before acting; optimistic concurrency assumes conflicts are rare, proceeds without locks, and validates at commit (typically with a version column), aborting or retrying if the data changed underneath. Deadlocks — cycles of transactions each waiting for a lock another holds — are the characteristic failure of locking and must be detected and broken by aborting a victim.

## Intuition

Pessimistic locking is reserving the meeting room before preparing your presentation: guaranteed access, but the room sits idle if you are slow, and two people reserving rooms in opposite orders can block each other forever. Optimistic concurrency is preparing without reserving and checking at the door whether someone took the room; usually fine, occasionally you redo your work. The right choice depends on contention: when many transactions fight over the same hot row (the last concert seat), optimistic retries thrash and pessimistic queuing wins; when conflicts are rare (editing different user profiles), pessimistic locks are pure overhead and risk.

## Diagram

```text
Txn A locks row 1, wants row 2     Txn B locks row 2, wants row 1
              \________ deadlock ________/
              detector aborts one; app retries
Optimistic: version check at write, abort on conflict (low contention).
Pessimistic: lock first (high contention, hot rows).
```

## How it works

**Lock granularity and modes.** Row locks maximise concurrency but cost memory/bookkeeping per lock; page locks (some engines) lock neighbours unintentionally; table locks suit DDL and bulk operations but serialise everything. Modes form a compatibility matrix: shared (S) locks coexist with each other but conflict with exclusive (X); update (U) locks signal intent to write and prevent the classic two-readers-both-upgrade deadlock; intention locks (IS/IX) at table level advertise row locks below so table-level operations know to wait. Two-phase locking (2PL) — acquire locks in a growing phase, release in a shrinking phase, strict 2PL holding write locks to commit — guarantees serializability but at contention cost.

**Deadlock handling.** Engines build a wait-for graph and periodically check for cycles (or use timeouts); on detecting one, they abort a chosen victim (often the transaction that has done least work) with a deadlock error, releasing its locks so others proceed. Applications must retry deadlock victims — the transaction is safe to re-run if it had no external side effects. Prevention beats detection: acquire locks in a consistent global order (e.g. ascending account ID), keep transactions short, and touch hot rows late or in a fixed sequence.

**Optimistic concurrency control.** Each row carries a version (integer or timestamp). Update becomes compare-and-swap:

```
UPDATE inventory SET qty = qty - 1, version = version + 1
WHERE sku = ? AND version = ?   -- version read earlier
-- rowcount 0 => someone else won; re-read and retry (bounded)
```

No locks are held during think time, which suits web workflows where a user edits a form for minutes. The cost is wasted work and retry storms under high contention on the same row — exactly where pessimistic locking or atomic conditional updates shine.

**Advisory and application locks.** Postgres advisory locks, Redis-based distributed locks (with fencing-token caveats), and `SELECT ... FOR UPDATE SKIP LOCKED` for job queues are locking used as a coordination tool: SKIP LOCKED lets many workers pull distinct queue rows without blocking each other, a pattern worth naming in interviews.

**Lock waits and timeouts.** Every lock acquisition should have a timeout (`lock_timeout`, `innodb_lock_wait_timeout`) so a stuck transaction degrades into errors rather than an ever-growing queue of waiters consuming connections. Monitor lock wait queues; a single hot row can serialise an entire service (throughput = 1 / lock hold time).

## Worked example (hypothetical)

Hypothetical: flash sale, 500 units of a product, 20,000 buyers in the first minute. Optimistic version-check updates on the single inventory row: nearly every attempt conflicts, retries multiply load, and most buyers churn through repeated failures — throughput collapses despite abundant CPU. Pessimistic `SELECT ... FOR UPDATE` on the inventory row serialises buyers through the lock: if the transaction holds it for 5 ms, throughput caps at 200/sec, so 500 units sell in 2.5 seconds of lock time but 20,000 waiters queue, timing out and exhausting connections. Better designs reduce contention itself: atomic conditional decrement (`UPDATE ... SET qty = qty - 1 WHERE qty > 0`) with minimal transaction scope, sharded inventory counters summed across N rows, or a queue/token admission system that only lets 500 buyers reach checkout. The interview point: locking strategy matters, but removing the hot spot beats tuning how you queue for it.

## Comparisons & trade-offs

| Dimension | Pessimistic locking | Optimistic (version check) |
|---|---|---|
| Conflict assumption | Likely | Rare |
| Locks held | During transaction/think time | None until commit |
| Failure mode | Deadlocks, lock queues | Aborts, retry storms |
| Hot-row throughput | Serialised but steady | Collapses under contention |
| Long think time | Dangerous | Natural fit |
| Typical use | Inventory, bookings, transfers | Profile edits, CMS, forms |

## Failure modes & traps

- **Inconsistent lock ordering** across code paths — the reliable recipe for production deadlocks.
- **Holding locks across network calls or user think time:** lock hold time directly caps throughput on contended rows.
- **No retry on deadlock/serialization errors:** the engine did its job; the application must re-run the transaction.
- **Optimistic retries without backoff or bounds** turning contention into a self-inflicted DDoS.
- **Gap/next-key lock surprises** (InnoDB repeatable read) where locking reads block inserts into ranges, not just existing rows.
- **Distributed locks without fencing:** a paused lock holder can wake after expiry and write anyway; fencing tokens checked by the resource are the real protection.

## Interview follow-ups

**Q: How do deadlocks happen and get resolved?** A: Cyclic lock waits; the engine detects the cycle in the wait-for graph and aborts a victim, whose transaction the application retries. Consistent lock ordering prevents most.

**Q: Optimistic vs pessimistic — decision rule?** A: Estimate conflict probability and think time: rare conflicts or long think time → optimistic; hot rows and short transactions → pessimistic or atomic updates.

**Q: Why does lock hold time cap throughput?** A: Contenders serialise through the lock, so max throughput on that row is 1/hold-time regardless of fleet size.

**Q: What is SKIP LOCKED for?** A: Queue-style row claiming: workers lock the next available row, skipping rows others hold, avoiding contention without a separate broker.

**Q: Row vs table locks?** A: Row locks maximise concurrency at bookkeeping cost; table locks suit DDL/bulk ops but serialise all access — granularity is a concurrency/overhead trade.

## Deep dive — derivations, edge cases and decision rules

Deadlock is a graph property: transactions are nodes, an edge $T_i \to T_j$ means $T_i$ waits for a lock $T_j$ holds, and a deadlock exists iff the wait-for graph contains a cycle. Detection cost is why engines check periodically or on wait timeouts rather than continuously, and victim choice (least work done, youngest transaction) is a heuristic to minimise wasted effort. Prevention by global lock ordering works because it makes cycles structurally impossible: if every transaction acquires locks in increasing order of some key, edges only point from lower-held to higher-wanted, and a cycle would require an edge that decreases — contradiction. The catch is that "every transaction" includes code paths written years apart, ORM-generated update orders, and foreign-key cascade locks taken implicitly by the engine, which is why ordering discipline must cover cascades and index-ordered updates, not just explicit `FOR UPDATE` clauses.

The optimistic-versus-pessimistic choice also has a formula. If conflicting writes to the same row arrive as a Poisson process at rate $\mu$ and your read-to-write window is $T$ (think time plus processing), the probability your version check fails is $p = 1 - e^{-\mu T}$. Expected attempts are $1/(1-p)=e^{\mu T}$, so optimistic cost grows exponentially in $\mu T$: at $\mu T = 0.1$, $p\approx 9.5\%$ and retries are noise; at $\mu T = 1$, $p\approx 63\%$ and you do $e\approx 2.7$ attempts per success; at $\mu T = 3$, $p\approx 95\%$ and optimistic concurrency has collapsed. Pessimistic locking instead serialises: throughput on the contended row is $1/h$ for hold time $h$, and queueing delay grows as utilisation $\rho = \lambda h$ approaches 1, with mean wait scaling like $\rho/(1-\rho)$ — so pessimistic fails by queue explosion when arrival rate $\lambda$ nears $1/h$, while optimistic fails by retry explosion when $\mu T$ grows. The two failure curves cross, and the crossing point is the decision.

$$
p_{\text{conflict}} = 1 - e^{-\mu T}, \qquad E[\text{attempts}] = e^{\mu T}, \qquad \text{pessimistic throughput} \leq \frac{1}{h}, \quad \rho = \lambda h
$$

**Second worked example (hypothetical).** Consider a hypothetical warehouse system where pickers claim bins: 300 pickers, each claim transaction reads a bin's status, then updates it, with $T\approx 200$ ms of application processing between read and write. Bins are plentiful (50,000), so conflicts on the same bin are rare: if claims spread uniformly, $\mu$ per bin is tiny and optimistic version checks succeed $\approx 99.9\%$ of the time — optimistic wins easily and no picker ever waits on a lock. Now a promotion makes one bin (the promoted product) the target of 40% of claims: claim rate $300$ pickers completing a claim every $\approx 20$ seconds gives $\lambda\approx 15$/sec overall, $6$/sec on the hot bin, so $\mu\approx 6$/sec and $\mu T = 6\times 0.2 = 1.2$, giving $p\approx 70\%$ conflict and $e^{1.2}\approx 3.3$ attempts per successful claim on that bin — pickers visibly retry and the bin becomes the bottleneck. Pessimistic locking with hold time $h=20$ ms (lock only around the update, not the 200 ms processing) caps hot-bin throughput at $50$/sec against $6$/sec offered, utilisation $\rho=0.12$, negligible queueing. Sensitivity: if processing inside the lock grows to $h=200$ ms, capacity falls to $5$/sec $< \lambda=6$/sec and the queue grows without bound — the same design flips from fine to broken purely through hold time, which is why lock scope, not lock choice, is usually the bug.

Edge cases: gap and next-key locks (InnoDB repeatable read) mean a locking read can block inserts of rows that do not exist yet, surprising teams who modelled locks as per-row. Lock escalation in some engines converts many row locks into a table lock, serialising unrelated work. Distributed locks add clock and pause failures: a holder paused past its lease expiry can resume and write concurrently with the new holder unless the resource checks a monotonic fencing token. Optimistic schemes using timestamps instead of integer versions can miss conflicts within clock resolution or under clock skew.

Decision rules: estimate $\mu T$ for the contended row; below $\approx 0.1$ use optimistic version checks, above $\approx 0.5$ use pessimistic locking or atomic conditional updates, and between them measure. Keep lock hold time $h$ in single-digit milliseconds and never span network calls; check $\lambda h < 0.7$ on hot rows to stay clear of queue explosion. Enforce a global lock-acquisition order (ascending primary key) in code review, including cascade paths. Set lock-wait timeouts (for example 1–5 seconds in OLTP) and retry deadlock/serialization victims with bounded jittered backoff. For queue-claiming patterns prefer `FOR UPDATE SKIP LOCKED` over optimistic claiming, since it removes contention rather than retrying through it.

### Sources

- [PostgreSQL explicit locking](https://www.postgresql.org/docs/current/explicit-locking.html)
- [MySQL InnoDB locking](https://dev.mysql.com/doc/refman/8.4/en/innodb-locking.html)

## Cheat sheet

- Pessimistic = lock first (hot rows); optimistic = version-check at commit (rare conflicts).
- Deadlocks: consistent ordering to prevent, victim abort + app retry to cure.
- Hot-row throughput = 1 / lock hold time; shrink transactions, remove hot spots.
- Always set lock timeouts; SKIP LOCKED for DB-backed queues.

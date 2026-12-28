---
title: ACID properties in depth
group: 5 · Databases
order: 85
---
# ACID properties in depth

> 5.1 Relational internals · Priority P0
## Definition

ACID is the set of guarantees a transaction system provides: Atomicity (a transaction's changes all happen or none do), Consistency (a transaction moves the database from one valid state to another, respecting declared constraints), Isolation (concurrent transactions do not interfere in ways that break correctness, to a specified degree), and Durability (once a transaction commits, its effects survive crashes). The term comes from Haerder and Reuter (1983), building on Jim Gray's work. Precision matters: each letter guarantees less than casual usage suggests, and none of them, alone or together, means "the data is correct" in a business sense.

## Intuition

Think of a bank transfer as the canonical transaction: debit account A and credit account B. Atomicity says you never see the debit without the credit. Consistency says the database's own rules — balances are numbers, accounts referenced exist, maybe balance ≥ 0 if declared as a constraint — hold before and after. Isolation says a concurrent transfer touching the same accounts does not produce a result impossible under some serial order (at the strongest level). Durability says once the bank tells you "done", a power cut does not un-happen it. Notice what is absent: if the application transfers the wrong amount to the wrong person, ACID faithfully and durably records that mistake. ACID protects the mechanics, not the intent.

## Diagram

```text
Atomicity:   all-or-nothing commit          [txn: debit+credit]
Consistency: invariants hold (FK, checks)   [balance >= 0]
Isolation:   concurrent txns do not corrupt each other
Durability:  committed data survives crash  [WAL fsync]
ACID is per-transaction scope; distributed scope costs coordination.
```

## How it works

**Atomicity** is implemented with undo information: the engine records before-images (undo log / rollback segments) or versions, so an aborted or crashed transaction's partial changes can be removed. In MVCC systems, aborted versions simply never become visible. Atomicity is also what makes retries safe to reason about: a failed transaction leaves no partial state to clean up.

**Consistency** is the odd letter out: it is largely a property of the application plus declared constraints (primary/foreign keys, unique, check constraints, triggers). The database enforces what you declare; invariants you never declare — "total debits equal total credits across the ledger" — are the application's responsibility, maintained by writing transactions that preserve them. Interviewers probe exactly this: consistency in ACID is not a mechanism the database magically provides.

**Isolation** is a spectrum, not a binary: read committed, repeatable read, snapshot isolation, serializable, each forbidding a defined set of anomalies (dirty reads, non-repeatable reads, phantoms, write skew). The SQL standard defines levels by anomalies prevented; real engines implement them with locking and/or MVCC, and defaults vary (Postgres and Oracle default to read committed; MySQL InnoDB to repeatable read). Saying "we use ACID" without naming the isolation level is an incomplete claim.

**Durability** rests on the write-ahead log: commit is acknowledged only after the commit record is flushed to durable storage, so crash recovery can redo it. Durability is bounded by the honesty of the storage stack and by configuration knobs that relax flushing; it also says nothing about surviving loss of the whole machine or datacentre — that is replication's job, with its own synchronous/asynchronous trade-offs.

```
transfer(A, B, 100):
  BEGIN
    UPDATE accounts SET balance = balance - 100 WHERE id = A AND balance >= 100
    -- check rowcount = 1, else ROLLBACK (insufficient funds)
    UPDATE accounts SET balance = balance + 100 WHERE id = B
  COMMIT   -- durable only after WAL flush; atomic: both or neither
```

**Scope limits.** ACID applies within one database (or one shard/partition in distributed stores that offer it). Across services, there is no atomic commit without distributed transaction protocols (2PC) and their availability costs; systems use sagas, outboxes, and idempotent retries instead, accepting eventual consistency between services while keeping ACID inside each service's database.

## Worked example (hypothetical)

Hypothetical: a ticketing system sells the last seat on a flight. Two buyers concurrently run: check seats remaining, insert booking, decrement counter. With atomicity alone, each transaction fully applies or not — but both can read "1 seat left" and both book, overselling. The fix is isolation plus a declared constraint: either run at serializable isolation (one transaction aborts with a serialization error and retries to find the seat gone), or make the decrement atomic and conditional — `UPDATE flights SET seats = seats - 1 WHERE id = ? AND seats > 0` and check the affected row count — letting the row lock serialise the contenders. Durability ensures the winning booking survives a crash after the confirmation email is sent; consistency constraints (foreign key to flight, unique booking reference) catch structural errors. The example shows the letters working together, and that atomicity by itself never prevented the oversell.

## Comparisons & trade-offs

| Guarantee | Mechanism | Does NOT guarantee |
|---|---|---|
| Atomicity | Undo log / version visibility | That the transaction was the right thing to do |
| Consistency | Declared constraints + app logic | Undeclared business invariants |
| Isolation | Locking / MVCC, per level | Freedom from all anomalies below serializable |
| Durability | WAL fsync before ack | Survival of machine/datacentre loss |
| ACID overall | Within one DB/partition | Atomicity across services or shards |

## Failure modes & traps

- **"ACID means consistent reads everywhere":** replicas can still lag; ACID on the primary says nothing about stale replica reads.
- **Assuming default isolation is serializable:** most defaults allow anomalies like write skew; name the level your design needs.
- **Undeclared invariants:** expecting the database to enforce rules never expressed as constraints or transactional checks.
- **Durability theatre:** async commit settings or lying write caches silently void the D.
- **Distributed ACID by wishful thinking:** two databases plus hope is not a transaction; use outbox/saga patterns and idempotency.
- **Long transactions:** holding a transaction open across user think-time or network calls blocks vacuum, holds locks, and bloats undo.

## Interview follow-ups

**Q: Which ACID letter is not really the database's job?** A: Consistency — the database enforces declared constraints, but preserving application invariants is on the transaction author.

**Q: Does atomicity prevent overselling?** A: No; atomicity is all-or-nothing per transaction. Preventing oversell needs isolation/conditional updates so concurrent transactions cannot both claim the last unit.

**Q: What does durability depend on physically?** A: The commit record reaching non-volatile storage before acknowledgement, and storage that honours flush requests; machine loss additionally needs synchronous replication.

**Q: Is snapshot isolation serializable?** A: No — it prevents many anomalies but allows write skew, where two transactions read overlapping data and write disjoint rows, jointly breaking an invariant.

**Q: How do you keep ACID-like behaviour across services?** A: You do not, directly: local ACID per service plus transactional outbox, idempotent consumers, and sagas with compensating actions for the cross-service flow.

## Deep dive — derivations, edge cases and decision rules

Formally, a transaction is a state transformer $T$ and consistency says: if state $S$ satisfies invariant predicate $I(S)$ and $T$ is written correctly, then $S'=T(S)$ satisfies $I(S')$. The database enforces only the fragment of $I$ expressed as constraints; the rest is a proof obligation on the application. Atomicity makes this compositional under failure: the observable states are $S$ and $S'$, never intermediates, so invariants need only hold at transaction boundaries. Isolation is the concurrency analogue — serializability says the interleaved execution is equivalent to some serial order $T_1;T_2;\dots;T_n$, so if each $T_i$ preserves $I$, the whole execution does. Weaker levels break that induction for specific invariant shapes: snapshot isolation preserves invariants over a single row (write-write conflicts abort) but not invariants of the form "predicate over a set remains true" when writers touch disjoint rows, which is exactly write skew. Durability is a probabilistic/physical claim layered underneath: after commit acknowledgement, the probability that $S'$ is lost equals the probability that the storage stack loses flushed data, which is why it is engineered (WAL, synchronous replication) rather than proved.

A useful derivation is the cost of strengthening each letter. Atomicity via undo/versioning costs write amplification proportional to changed bytes. Isolation via serializable execution costs aborts: if transactions conflict with probability $p$ per attempt and retries are independent, expected attempts per success are $1/(1-p)$, so $p=0.1$ costs 11% extra work while $p=0.5$ doubles it and $p\to 1$ is livelock. Durability via synchronous replication to a standby at round-trip latency $d$ adds $d$ to every commit; at $d=30$ ms cross-region, a single client connection caps at $\approx 33$ commits/sec and even 1,000 concurrent clients pay 30 ms of latency floor.

$$
E[\text{attempts}] = \frac{1}{1-p}, \qquad \text{commit latency} \geq d_{\text{sync replica}}, \qquad I(S)\ \wedge\ T\ \text{correct} \Rightarrow I(T(S))
$$

**Second worked example (hypothetical).** Consider a hypothetical double-entry ledger processing 40,000 transfers/sec, invariant: sum of all account balances is constant and no balance goes negative. Each transfer debits one account and credits another inside one transaction, with a `CHECK (balance >= 0)` constraint as the declared fragment of $I$; the constant-sum fragment is undeclared and rests entirely on every code path writing both legs. Now add a fee feature: a buggy deploy credits fees to a revenue account without the matching debit for 20 minutes. Atomicity, isolation, and durability all perform flawlessly — every wrong transfer commits atomically, serializably, and durably — while the ledger silently creates money at $40{,}000\times 1{,}200$ seconds $=48$ million transfers, say 0.1% affected, i.e. 48,000 phantom credits. Detection requires an invariant audit job recomputing $\sum \text{balances}$ against the known constant, because no ACID letter will flag it. Sensitivity: had the sum invariant been enforced by a deferred constraint trigger checking both legs per transaction, the bug would have failed loudly on the first transfer at a cost of one extra indexed aggregation per commit — cheap insurance at this scale, and the general lesson is to declare every invariant the engine can check.

Edge cases: constraints can be deferred to commit time, which is necessary for cyclic foreign keys but means violations surface late. Unique constraints under concurrency are enforced with speculative insertion and waiting, so two concurrent inserts of the same key serialise rather than both failing cleanly. "Atomic" DDL varies: Postgres wraps most DDL transactionally, MySQL largely does not, so a failed migration can leave half-applied schema in one engine and none in the other. Long transactions degrade every letter at once — they hold locks (isolation cost), pin snapshots (storage), and widen the window in which a crash forces large undo. Finally, ACID says nothing about read freshness from replicas or about exactly-once delivery to external systems; a committed transaction plus a crashed email send is the outbox problem, not an ACID failure.

Decision rules: declare invariants as constraints whenever they are row-local or key-based (checks, uniques, foreign keys) — the engine checking is strictly better than application hope. Name the isolation level per use case; require serializable or explicit locking only where a set-predicate invariant exists, and budget retry capacity using $1/(1-p)$ with measured conflict rates. Keep transactions short — milliseconds, never spanning network calls or user think time — and treat any transaction open over a few seconds in OLTP as a defect. Pay for synchronous replication when the loss of acknowledged commits is unacceptable, and state the added commit latency $d$ explicitly in the design. Run periodic invariant audits for the undeclared fragment of $I$; ACID guarantees mechanics, audits guarantee meaning.

### Sources

- [PostgreSQL transaction isolation](https://www.postgresql.org/docs/current/transaction-iso.html)
- [PostgreSQL transactions tutorial](https://www.postgresql.org/docs/current/tutorial-transactions.html)

## Cheat sheet

- A: all-or-nothing (undo/versions). C: declared constraints + app invariants. I: level-dependent anomaly prevention. D: WAL flushed before ack.
- Always name the isolation level; defaults are not serializable.
- ACID scope = one database/partition; across services use sagas/outbox.
- ACID never guarantees the business logic was correct.

---
title: MVCC and snapshot isolation
group: 5 · Databases
order: 87
---
# MVCC and snapshot isolation

> 5.1 Relational internals · Priority P1
## Definition

Multi-version concurrency control (MVCC) keeps multiple versions of each row so that readers can see a consistent snapshot as of a point in time without blocking writers, and writers do not block readers. Snapshot isolation is the transaction semantics MVCC commonly implements: each transaction reads from the snapshot of data committed before it started (or before its first statement), and write-write conflicts are detected at write/commit time. Postgres, MySQL InnoDB, and Oracle all use MVCC variants, differing in where old versions live and how they are cleaned up.

## Intuition

Instead of editing the one copy of a document while others are reading it, MVCC photocopies: a writer creates a new version, readers keep reading the version that was current when they started, and old photocopies are shredded once nobody needs them. That is why a long analytical query and a stream of updates coexist without locking each other out — they are literally looking at different versions. The costs move elsewhere: storage for version chains, bookkeeping to decide which version each transaction may see, and garbage collection of versions no snapshot can still need.

## Diagram

```text
Row versions: v1 (xmin=10) -> v2 (xmin=25) -> v3 (xmin=40)
Reader snapshot at txn 30 sees v2; writer creates v3, no read lock.
Old versions reclaimed by vacuum/GC once no snapshot needs them.
Long-running txn pins old versions: bloat grows.
```

## How it works

**Version chains and visibility.** Each row version carries transaction IDs: Postgres stores `xmin` (creating transaction) and `xmax` (deleting/updating transaction) in the tuple header; InnoDB stores a roll pointer to undo-log records reconstructing older versions. A transaction with snapshot timestamp/ID S sees the newest version whose creator committed before S and whose deleter had not committed before S. Visibility checks consult the commit-status log (Postgres `pg_xact` / clog, in-memory transaction status) to decide whether a given transaction ID committed, aborted, or is still running.

```
version chain for row 42:
  v3: balance=70   xmin=tx900 (committed)   xmax=-
  v2: balance=100  xmin=tx850 (committed)   xmax=tx900
  v1: balance=150  xmin=tx800 (committed)   xmax=tx850
snapshot at tx880 sees v2; snapshot at tx950 sees v3
```

**Write conflicts.** If two concurrent transactions update the same row, the second typically waits (Postgres read committed re-evaluates the newest version after the first commits; repeatable read aborts with a serialization error — first-committer-wins / first-updater-wins). Readers never wait for writers, which removes the classic reader-writer deadlock class, though writer-writer deadlocks remain possible.

**Garbage collection.** Old versions must be reclaimed once no active snapshot can see them. Postgres vacuum scans tables, removes dead tuples, updates visibility maps and free-space maps; autovacuum triggers based on dead-tuple thresholds. InnoDB purge removes undo records no longer needed by any read view. The failure mode is a long-running transaction pinning an old snapshot: vacuum cannot remove versions newer transactions have superseded, tables and indexes bloat, and in Postgres, transaction-ID wraparound protection eventually forces aggressive vacuuming or, in the extreme, read-only shutdown to prevent data loss.

**Update mechanics differ.** Postgres updates create a whole new tuple version (HOT — heap-only tuple — optimisation avoids index updates when indexed columns are unchanged and space exists on the page). InnoDB updates in place in the clustered index and writes the before-image to undo. Both pay write amplification under update-heavy loads; Postgres additionally pays index-entry churn for non-HOT updates.

**Snapshot isolation semantics.** A transaction's reads are repeatable and free of dirty/non-repeatable/phantom anomalies as observed through its snapshot. What snapshot isolation does not prevent is write skew, because disjoint writes never conflict. Serializable Snapshot Isolation (SSI) layers dependency tracking on top to detect dangerous structures and abort one participant.

## Worked example (hypothetical)

Hypothetical: a reporting query aggregates 50 million orders over 3 minutes while the application commits 2,000 order updates/sec. Under locking-based read committed with shared locks, either the report blocks writers or sees a shifting, inconsistent mixture. Under MVCC, the report's snapshot is fixed at start; updates create new versions alongside; the report reads a coherent as-of view and writers proceed unimpeded. The bill: 3 minutes x 2,000 updates/sec = 360,000 superseded row versions that vacuum cannot reclaim until the report finishes, plus index entries pointing at them. If reports like this run continuously, bloat grows and vacuum must work harder; mitigations include running analytics on a replica, shortening report transactions, and tuning autovacuum aggressiveness for hot tables. That trade — reader/writer non-blocking in exchange for version storage and GC — is MVCC in one paragraph.

## Comparisons & trade-offs

| Dimension | MVCC | Lock-based (2PL) |
|---|---|---|
| Readers vs writers | Never block each other | Shared/exclusive lock conflicts |
| Read consistency | Snapshot as of start | Depends on lock duration/level |
| Storage | Version chains, bloat risk | Single version + undo |
| Cleanup | Vacuum/purge, wraparound care | Lock release only |
| Deadlocks | Writer-writer only | Reader-writer too |
| Long transactions | Pin versions, bloat | Hold locks, block others |

## Failure modes & traps

- **Long-running transactions** (idle-in-transaction sessions, forgotten analytics) pinning snapshots and causing table/index bloat.
- **Autovacuum falling behind** on update-heavy tables: dead tuples accumulate, scans slow, disk fills; tune per-table thresholds.
- **Transaction ID wraparound** in Postgres when vacuum is neglected — an availability cliff, not a gradual degradation.
- **Assuming MVCC equals serializable:** snapshot isolation permits write skew; correctness-critical invariants need SSI, locking, or constraints.
- **Update-heavy wide rows:** every update versions the whole tuple in Postgres; narrow hot tables or HOT-friendly layouts help.
- **Replica snapshot conflicts:** queries on a hot-standby replica can be cancelled when replay needs to remove versions they are reading.

## Interview follow-ups

**Q: How does MVCC let readers and writers not block?** A: Writers create new versions; readers follow version chains to the version visible in their snapshot, so neither waits for the other's locks.

**Q: What decides version visibility?** A: Creator/deleter transaction IDs compared against the reader's snapshot and the commit-status of those transactions.

**Q: What is vacuum/purge for, and what blocks it?** A: Reclaiming versions no snapshot can see; the oldest active transaction sets the horizon, so long transactions block reclamation and cause bloat.

**Q: Two transactions update the same row — what happens?** A: One wins; the other waits and re-evaluates (read committed) or aborts (repeatable read/snapshot), never silently overwriting.

**Q: MVCC vs locking — when prefer locking?** A: When invariants span rows and must be enforced by serialising access (or use SSI); MVCC alone gives snapshot reads, not serializability.

## Deep dive — derivations, edge cases and decision rules

Visibility is a predicate over transaction IDs. Let a version $v$ have creator $x_{\min}(v)$ and deleter/updater $x_{\max}(v)$, and let reader $R$ have snapshot consisting of a horizon $H_R$ (the next transaction ID at snapshot time) and a set $A_R$ of transactions active at that moment. Version $v$ is visible to $R$ iff $x_{\min}(v)$ committed, $x_{\min}(v) < H_R$, $x_{\min}(v) \notin A_R$, and either $x_{\max}(v)$ is unset/aborted or $x_{\max}(v)$ committed after the snapshot (or is in $A_R$). Every MVCC read is this predicate evaluated along a version chain, which is why commit-status lookups and hint bits exist: without caching "transaction $x$ committed" in the tuple header, each visibility check would consult the commit log. The garbage-collection horizon is the minimum over active snapshots, $H_{\min}=\min_R H_R$; any version superseded by a transaction older than $H_{\min}$ and invisible to all active snapshots is reclaimable, and nothing newer is. Bloat growth is therefore an integral: dead versions accumulate at the update rate $u$ (versions/sec) for as long as the oldest snapshot pins them, giving pinned dead versions $\approx u \times \text{age of oldest snapshot}$.

$$
\text{visible}_R(v) \iff x_{\min}(v)\ \text{committed before snapshot}_R \ \wedge\ x_{\max}(v)\ \text{not committed before snapshot}_R, \qquad \text{pinned} \approx u \cdot t_{\text{oldest}}
$$

Update mechanics set the constant factor. A Postgres non-HOT update writes a new heap tuple plus new entries in every index, so a table with $k$ indexes pays roughly $k+1$ insertions per update; a HOT update (indexed columns unchanged, space on the same page) pays one heap tuple and no index work, which is why fill factor below 100 on update-heavy tables is a performance feature, not wasted space. InnoDB instead updates in place and writes the before-image to undo, so its version chain lives in undo segments and read cost grows with chain length for old snapshots.

**Second worked example (hypothetical).** Imagine a hypothetical feature-flag and pricing service: a `prices` table of 2 million SKUs receives 5,000 price updates/sec during a sale event, while a pricing-audit transaction runs a 10-minute consistency scan. Pinned dead versions $\approx 5{,}000 \times 600 = 3$ million superseded tuples that vacuum cannot reclaim until the audit ends — 1.5$\times$ the live table size in dead weight, and index scans must skip dead entries pointing at them. If each tuple is $\approx 120$ bytes, that is $\approx 360$ MB of bloat from one audit run; harmless once, but if audits run back-to-back continuously, the horizon never advances and bloat becomes steady-state, roughly doubling table size and halving effective cache. Sensitivity: shortening the audit to 60 seconds by scanning a replica instead cuts pinned versions to 300,000 ($\approx 36$ MB), a 10$\times$ improvement from moving the reader, not from tuning vacuum. Conversely, if update rate rises to 50,000/sec, even a 60-second snapshot pins 3 million versions — at that point the design answer is partitioning hot SKUs, batching price updates, or accepting replica lag for audits. The arithmetic $u \cdot t_{\text{oldest}}$ tells you which lever matters before you touch any knob.

Edge cases: idle-in-transaction sessions are the classic horizon pinners — a connection that ran one `SELECT` and sat idle holds a snapshot indefinitely, and prepared transactions pin the horizon even with no session attached. Replication slots and hot-standby feedback trade primary bloat against replica query cancellations. Transaction-ID wraparound is the extreme form of horizon failure: with 32-bit IDs and aggressive update rates, vacuum must freeze old tuples before IDs wrap, and anti-wraparound vacuum ignores throttling, causing I/O storms. Snapshot-too-old settings can deliberately error long queries to protect the horizon. Finally, MVCC does not make reads free: a snapshot far behind the present follows long version chains (InnoDB) or skips many dead tuples (Postgres), so "readers never block" is true while "old readers are fast" is not.

Decision rules: monitor oldest-snapshot age and dead-tuple ratio per table; alert when $u \cdot t_{\text{oldest}}$ projects bloat beyond roughly 20–30% of live size. Set statement and idle-in-transaction timeouts on OLTP paths (seconds to a few minutes) so horizons cannot pin silently. Run long analytics on replicas or snapshots/exports, not the primary. Tune autovacuum per hot table (lower scale factor) rather than globally, and keep fill factor around 70–90 where HOT updates matter. Treat wraparound headroom (`age(datfrozenxid)`) as an availability metric with alerts well before forced vacuum, not as trivia.

### Sources

- [PostgreSQL MVCC introduction](https://www.postgresql.org/docs/current/mvcc-intro.html)
- [PostgreSQL routine vacuuming](https://www.postgresql.org/docs/current/routine-vacuuming.html)

## Cheat sheet

- Versions + snapshots: readers see as-of state, writers create new versions.
- Visibility from xmin/xmax (or undo chain) vs snapshot + commit status.
- GC (vacuum/purge) bounded by oldest active snapshot; long txns = bloat.
- Snapshot isolation ≠ serializable: write skew remains.

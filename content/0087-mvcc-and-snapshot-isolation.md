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

## Cheat sheet

- Versions + snapshots: readers see as-of state, writers create new versions.
- Visibility from xmin/xmax (or undo chain) vs snapshot + commit status.
- GC (vacuum/purge) bounded by oldest active snapshot; long txns = bloat.
- Snapshot isolation ≠ serializable: write skew remains.

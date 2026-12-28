---
title: Embedded databases (SQLite) in system design
group: 5 · Databases
order: 111
---
# Embedded databases (SQLite) in system design

> 5.3 Database types & specialised stores · Priority P2
## Definition

An embedded database runs inside the application process as a library, storing data in local files, with no separate server, network protocol, or administration. SQLite is the dominant example: a full SQL engine with ACID transactions, B-tree storage, and a single-file database format, deployed in billions of devices — every phone, browser, and countless applications. In system design, embedded databases appear at the edge (mobile/offline-first apps, IoT, desktop), as local caches/materialised views inside services, and increasingly as per-tenant/per-user database files in server architectures.

## Intuition

A client-server database is a bank branch: you travel there, queue, and a teller processes transactions with full ceremony. An embedded database is cash in your pocket plus a notebook: instant access, works offline, no queue — but only you hold it, and if your pocket is lost, so is the notebook unless you copied it elsewhere. SQLite's genius is giving the notebook full SQL and ACID discipline: the file format is stable, transactions are atomic even across power loss (with correct journal settings), and the whole engine is a few hundred kilobytes of C with no configuration.

## Diagram

```text
App process [ SQLite library --> local DB file ]  (no server, no RTT)
  Mobile/desktop: offline-first, sync later
  Server: per-tenant files, local read replicas, edge caches
Single-writer model; WAL mode helps reader/writer concurrency.
```

## How it works

**Architecture.** Library linked into the process; database is one file (plus WAL/journal sidecars). B-tree pages (default 4 KB), page cache in process memory, SQL planner with indexes, triggers, views, JSON functions, FTS5 full-text search, and extensions. Concurrency model: many readers, one writer at a time — database-level write lock, mitigated by WAL mode where readers proceed while a writer appends to the write-ahead log. Single-writer is the fundamental scaling limit and, for edge workloads, usually irrelevant.

**Durability and journal modes.** Rollback journal (delete/truncate) or WAL mode; `synchronous=FULL` fsyncs at commit for power-loss safety, `NORMAL` trades a small loss window for speed. Correct fsync behaviour on the device filesystem decides real durability — mobile flash and filesystems vary. Atomic commit, savepoints, and hot backup APIs are built in.

```
WAL mode: readers read snapshot from db+wal; single writer appends frames
checkpoint: fold WAL back into main file periodically
limits: one writer; file size TB-scale in theory, practical far lower
        network filesystems (NFS/SMB) break locking assumptions - avoid
```

**Edge/offline design pattern.** Mobile app stores its working set in SQLite, syncs with server when online: local writes queued in an outbox table, server changes pulled and merged, conflicts resolved by last-write-wins, version vectors, or CRDTs depending on data. The embedded DB provides instant UI, offline capability, and structured queries (search, filtering) impossible with flat files. Encryption at rest via SQLCipher or platform file encryption.

**Server-side uses.** Per-tenant SQLite files (thousands of small databases, one per customer — isolation and easy tenant export/delete), local read replicas/materialised views inside services (download snapshot, query locally at memory speed), application state for single-node tools, and test fixtures. Litestream/LiteFS-style tools replicate SQLite WAL to object storage/other nodes, adding durability and read scaling to the embedded model. Cloudflare D1 and Turso (libSQL) productise SQLite-at-the-edge with replication.

**When it breaks.** Multi-process/multi-node writers, datasets needing concurrent write throughput beyond one writer, network-filesystem storage, and workloads needing centralised access control/auditing. Also user/permission model: file access is all-or-nothing; anyone with the file has the data.

## Worked example (hypothetical)

Hypothetical: a field-service app for technicians in low-connectivity areas. Each device holds SQLite with assigned jobs, parts catalogue (50k rows), and customer history for its region (~200 MB). UI queries run locally in milliseconds with zero network. Completed job forms write locally in a transaction plus an outbox row; when connectivity returns, a sync engine pushes outbox entries (idempotency keys per form) and pulls updates (new assignments, catalogue deltas by version). Conflicts: job status is server-authoritative, technician notes append-merge, parts usage decrements server-side with reconciliation. Server remains system of record (Postgres); SQLite is the edge replica that makes offline work possible. Sizing check: single writer is fine (one user per device), file size manageable, WAL mode for concurrent UI reads during sync writes.

## Comparisons & trade-offs

| Dimension | Embedded (SQLite) | Client-server (Postgres) | Key-value embedded (RocksDB) |
|---|---|---|---|
| Deployment | Library + file | Server process/cluster | Library + directory |
| Query | Full SQL, indexes, FTS | Full SQL, richer | Key lookups/scans |
| Concurrency | Many readers, 1 writer | Many writers, MVCC | Many writers (LSM) |
| Network | None, in-process | RTT per query | None |
| Scaling | Per-device/per-tenant files | Vertical + replicas/shards | Per-process |
| Best fit | Edge, offline, per-tenant | Shared system of record | High-write local storage |

## Failure modes & traps

- **Multiple writers/nodes sharing one file** over network filesystems — locking breaks, corruption follows.
- **Synchronous settings ignored:** default journal modes may lose committed transactions on power loss; set WAL + synchronous deliberately.
- **Unbounded file growth** without vacuum/auto-vacuum and retention on devices with small storage.
- **Sync conflicts unplanned:** offline edits colliding with server state need explicit resolution rules per entity.
- **Treating device data as backed up:** lost phone = lost unsynced work; sync early, encrypt at rest.
- **Long write transactions** blocking the single writer and stalling UI/sync.

## Interview follow-ups

**Q: When does SQLite belong in a system design?** A: Edge/offline-first clients, per-tenant database files, local materialised views/caches, and single-node applications needing SQL without server ops.

**Q: Concurrency model?** A: Many readers, one writer; WAL mode lets readers proceed during writes. Multi-writer shared access needs a client-server database.

**Q: Durability settings that matter?** A: WAL journal mode plus synchronous=FULL for power-loss-safe commits, trusting filesystem fsync honesty.

**Q: Offline sync design?** A: Local outbox with idempotency keys, versioned pull of server changes, per-entity conflict rules, server as system of record.

**Q: Per-tenant SQLite on servers — why?** A: Isolation, trivial tenant export/deletion, no noisy neighbours; costs are fleet management and cross-tenant queries needing aggregation elsewhere.

## Deep dive — derivations, edge cases and decision rules

SQLite throughput is governed less by SQL parsing than by serialised commit cost. In WAL mode a writer appends changed pages as frames to the $-wal$ file, then a commit frame makes the transaction visible; readers pin a snapshot by remembering the last valid commit frame they saw. Let a transaction dirty $p$ pages of size $B$ bytes, let $t_{fsync}$ be the durable-sync latency, and let $t_{cpu}$ cover page-cache and B-tree work. The maximum sustained commit rate for one writer is approximately the reciprocal of the serial section, not of total work, because the write lock admits exactly one writer:

$$
\lambda_{max} \approx \frac{1}{t_{cpu} + t_{fsync} + \frac{pB}{v_{write}}}, \qquad T_{checkpoint} \approx \frac{S_{wal}}{v_{write}}
$$

where $v_{write}$ is sequential write bandwidth and $S_{wal}$ is WAL size at checkpoint. Two consequences follow. First, batching $k$ logical updates into one transaction amortises $t_{fsync}$ over $k$ updates, so throughput rises almost linearly until $pB/v_{write}$ dominates. Second, page size trades B-tree fan-out against write amplification: larger pages (8–16 KiB) reduce tree height and overflow chains for large rows, but a one-row update rewrites a whole page frame, so random small updates pay amplification $A \approx B / s_{row}$. Index count multiplies $p$: each secondary index touched adds roughly one dirtied leaf page, so write cost scales as $O(1 + n_{idx})$ pages per row even when the logical change is tiny.

**Second worked example (hypothetical).** Consider a hypothetical desktop analytics tool ingesting sensor readings on an SSD, distinct from the field-service case above: 2,000 readings per second, each a 120-byte row, with three secondary indexes, 4 KiB pages, and $t_{fsync}=1.5$ ms under `synchronous=FULL`. Committing each reading separately caps throughput near $1/0.0015 \approx 667$ commits/s before CPU cost, so the ingest queue grows unboundedly despite trivial data volume (240 KB/s). Batching 100 readings per transaction gives 20 commits/s, sync cost falls to 30 ms of wall time per second, and each commit dirties roughly $100$ table pages if inserts are append-ordered but up to $300$ index leaf pages if index keys are random — about 1.6 MB of WAL per commit, or 32 MB/s, which then becomes the binding constraint. Sensitivity: switching to `synchronous=NORMAL` in WAL mode removes most per-commit syncs (sync mainly at checkpoint), lifting the ceiling toward CPU limits, at the price that an OS crash or power loss can roll back recently committed transactions, though the database itself stays uncorrupted. Raising page size to 16 KiB cuts index leaf count roughly fourfold for range scans but quadruples frame size for scattered updates; it helps this workload only if index inserts cluster. The lesson is to measure which term in the denominator dominates before tuning anything.

Edge cases cluster around locking and file lifecycle. A reader holding an old snapshot prevents checkpoint truncation, so a long-lived read transaction during heavy writes lets the WAL grow without bound — disk-full failures then masquerade as database errors. `SQLITE_BUSY` is not corruption; it signals lock contention, and retrying without `busy_timeout` and jitter turns contention into a thundering herd. Copying the main file without its $-wal$ sidecar, or copying while a writer is active without the backup API, yields a silently stale or torn database. Foreign keys are off unless `PRAGMA foreign_keys=ON` is set per connection, a classic source of orphaned rows after migrations. Finally, `VACUUM` rewrites the whole file and needs roughly twice the database size in free space, so it cannot rescue a nearly full device.

Decision rules with thresholds: choose embedded SQLite when writers per database file are one process (or a handful serialised by short transactions under about 10 ms), the working set fits comfortably on local disk (say under 10–50 GB per file), and queries are local to one tenant or device. Batch writes so commit rate stays below roughly $0.3/t_{fsync}$; if required commits exceed about 1,000/s with `FULL` sync on commodity SSDs, restructure into batches or accept `NORMAL`. Keep WAL autocheckpoint near 1,000 pages by default, but alert if WAL exceeds 10% of database size or 256 MB, which indicates a stuck reader. Set `busy_timeout` to 1–5 s for multi-threaded apps and treat repeated `SQLITE_BUSY` above 1% of writes as a signal to shorten transactions or move to a client-server store. If two hosts must write the same logical dataset concurrently, or access control must be per-user rather than per-file, embedded storage has already lost — replicate to a server instead of sharing the file.

### Sources

- [SQLite Write-Ahead Logging](https://www.sqlite.org/wal.html)
- [SQLite File Locking And Concurrency](https://www.sqlite.org/lockingv3.html)## Cheat sheet

- Library + single file, full SQL/ACID, zero administration.
- Many readers, one writer; WAL mode + synchronous=FULL for durability.
- Edge/offline, per-tenant files, local views are the design patterns.
- Never share the file across nodes/network filesystems; plan sync conflicts.

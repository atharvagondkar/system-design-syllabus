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

## Cheat sheet

- Library + single file, full SQL/ACID, zero administration.
- Many readers, one writer; WAL mode + synchronous=FULL for durability.
- Edge/offline, per-tenant files, local views are the design patterns.
- Never share the file across nodes/network filesystems; plan sync conflicts.

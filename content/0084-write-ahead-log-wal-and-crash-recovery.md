---
title: Write-ahead log (WAL) and crash recovery
group: 5 · Databases
order: 84
---
# Write-ahead log (WAL) and crash recovery

> 5.1 Relational internals · Priority P1
## Definition

A write-ahead log (WAL) is an append-only record of changes that a database writes and flushes to durable storage before applying those changes to its main data files — or, more precisely, before acknowledging the transaction as committed. On crash, the database replays the log to redo committed changes that had not yet reached the data files and undo uncommitted ones, restoring a consistent state. The WAL is the mechanism behind the D in ACID, and the same idea appears as the redo log in MySQL/InnoDB, the journal in filesystems, and the commit log in Kafka-style systems.

## Intuition

Imagine updating a ledger book with a pen: if power fails mid-page, you cannot tell which entries were finished. Instead, first write every intended change into a bound diary, in order, and only then copy changes into the ledger at leisure. After a crash, read the diary: anything recorded there is re-applied to the ledger; anything not in the diary never officially happened. The diary is append-only, so writing it is fast sequential I/O, while the expensive random updates to the ledger can be batched, reordered, and done lazily. The rule that makes it work is in the name: the log record reaches disk before the data change it describes is allowed to.

## Diagram

```text
Txn --> append WAL record --> fsync WAL --> ack commit
              |                                |
              v                                v
        apply to data pages later        crash? replay WAL
Rule: log reaches durable storage before the change is acknowledged.
Checkpoint bounds replay; archive WAL for point-in-time recovery.
```

## How it works

**The protocol.** For each transaction, the engine appends log records describing its changes (in Postgres, physical page-level redo records identified by log sequence number, LSN; in other systems, logical row changes). Commit means: the commit record is flushed to durable storage (`fsync`) — only then is success reported to the client. Data pages in the buffer pool may be written back to the data files much later, in any order, because the WAL can reconstruct them.

```
commit path:
  append change records to WAL buffer
  append COMMIT record; fsync WAL        <- durability point
  acknowledge client
  (later, lazily) flush dirty data pages to data files

recovery:
  start from last checkpoint LSN
  replay records forward (redo), restoring committed changes
  roll back transactions with no commit record (undo / ignore)
```

**Checkpoints.** Replaying an unbounded log would make recovery arbitrarily slow, so periodically the engine checkpoints: flush all dirty pages up to a known LSN, record that position, and allow WAL segments before it to be recycled or archived. Recovery then replays only from the last checkpoint. Checkpoint frequency trades steady-state I/O (frequent checkpoints flush more pages) against recovery time (infrequent checkpoints mean longer replay).

**Group commit.** An `fsync` per transaction caps commit rate at disk flush latency — historically ~100–1,000/sec on spinning disk, far better on NVMe but still a serialisation point. Group commit batches several transactions' records into one flush, amortising the cost: throughput rises sharply, at the price of each commit waiting for the batch window (often a few hundred microseconds to milliseconds).

**Beyond crash recovery.** The WAL doubles as a replication and integration stream: Postgres physical replication ships WAL to replicas; logical decoding turns WAL into row-change events for CDC (Debezium); archiving WAL segments enables point-in-time recovery — restore a base backup, replay WAL up to any timestamp. This is why WAL retention and archiving health are operationally critical: a broken archiver fills the disk with unrecyclable segments and eventually halts the database.

**Durability knobs and their honesty.** `synchronous_commit = off` in Postgres acknowledges before the WAL flush, risking loss of the last ~milliseconds of commits on crash for higher throughput. Similar knobs exist everywhere (MySQL `innodb_flush_log_at_trx_commit`, Redis AOF `appendfsync`). Also, `fsync` is only as honest as the storage stack: volatile write caches in disks/controllers without battery/flash backup can acknowledge flushes that a power loss then erases.

## Worked example (hypothetical)

Hypothetical: a payments database commits 3,000 transactions/sec, each generating ~2 KB of WAL. WAL volume = 6 MB/sec ≈ 520 GB/day — the number that sizes archive storage and replica bandwidth. With group commit batching ~30 transactions per flush, the disk sees ~100 fsyncs/sec, trivial for NVMe, while commit latency stays around the batch delay plus flush, say 1–2 ms. Checkpoints every 5 minutes bound crash replay to at most 5 minutes of WAL (1.8 GB), replayable in well under a minute at sequential read speeds. If the same system set `synchronous_commit = off` to chase throughput, a crash could silently lose the last few hundred milliseconds of acknowledged payments — a trade-off that must be a conscious product decision, never a default.

## Comparisons & trade-offs

| Approach | Durability | Commit latency | Notes |
|---|---|---|---|
| WAL + fsync per commit | No committed loss | Flush-bound | Safest, slowest naive form |
| WAL + group commit | No committed loss | Batch delay + flush | Standard production answer |
| WAL, async flush | Lose last ms–s of commits | Very low | Only if loss is acceptable |
| No WAL, write data directly | Torn/corrupt pages on crash | Random I/O per commit | Not viable for real databases |
| Shadow paging / copy-on-write | Atomic via root pointer swap | Copy cost per update | LMDB/SQLite-style alternative |

## Failure modes & traps

- **Acknowledging before fsync** while claiming durability — the classic silent data-loss bug, often via a mis-set config knob.
- **WAL disk full:** archiving or a lagging replica prevents segment recycling; the database stops accepting writes. Monitor WAL directory growth and replication slots.
- **Checkpoint storms:** overly aggressive checkpoints cause periodic I/O spikes and latency tails; spread checkpoint writes over the interval.
- **Trusting lying storage:** consumer drives and some cloud volumes cache writes; verify flush semantics end-to-end for serious durability needs.
- **Confusing WAL with backup:** WAL replay needs a base backup; the log alone, without a starting snapshot, restores nothing.
- **Long transactions pinning WAL:** an open transaction or replication slot can prevent recycling gigabytes of segments.

## Interview follow-ups

**Q: Why write the log before the data?** A: So that any change visible in data files is guaranteed reconstructible, and any committed change not yet in data files can be redone; reversing the order leaves crash windows with unrecoverable partial updates.

**Q: What exactly does commit wait for?** A: The commit record flushed to durable storage — not the data pages. Data-page flushing happens lazily and is covered by redo.

**Q: How does recovery know what to undo?** A: Transactions without a commit record in the replayed log are treated as aborted; their changes are rolled back or simply never made visible, depending on engine design.

**Q: What is group commit buying?** A: Amortising one fsync across many transactions, raising commit throughput by orders of magnitude for a small latency increase.

**Q: How does WAL enable point-in-time recovery and CDC?** A: Archived WAL plus a base backup replays to any chosen timestamp; logical decoding of the same stream yields row-level change events for downstream systems.

## Cheat sheet

- Rule: log record durable before data change / before commit ack.
- Commit = WAL fsync; data pages flush lazily; checkpoints bound replay.
- Group commit amortises fsync; async commit trades durability for speed — say so explicitly.
- WAL also powers replication, CDC, and PITR; a full WAL disk halts writes.

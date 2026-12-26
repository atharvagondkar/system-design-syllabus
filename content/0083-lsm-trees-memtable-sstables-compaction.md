---
title: LSM trees: memtable, SSTables, compaction
group: 5 · Databases
order: 83
---
# LSM trees: memtable, SSTables, compaction

> 5.1 Relational internals · Priority P0
## Definition

A log-structured merge tree (LSM tree) is a write-optimised storage engine that buffers writes in an in-memory sorted structure (the memtable), flushes it to immutable sorted files on disk (SSTables), and merges those files in the background through compaction. Reads check the memtable and then SSTables from newest to oldest, using bloom filters and sparse indexes to skip files that cannot contain the key. LSM engines power Cassandra, RocksDB/LevelDB, HBase, and the storage layer of many NoSQL and time-series systems, because they convert random writes into sequential ones.

## Intuition

A B-tree updates data in place: every write seeks to the page where the key lives and modifies it, which on spinning disk — and even on SSD under write amplification — is expensive for write-heavy loads. An LSM tree instead keeps a notebook: jot changes in memory in sorted order, periodically photocopy the notebook into an immutable sorted file, and occasionally merge several files into one tidy edition, discarding overwritten and deleted entries. Writes are always appends, so they are fast and sequential. The bill arrives on reads, which may consult several files, and in background compaction, which rewrites data repeatedly to keep read cost bounded.

## Diagram

```text
Writes --> Memtable (sorted, RAM) --flush--> SSTable L0 (immutable)
                                                | compaction merge
Reads: memtable + SSTables (bloom filters skip most files)
Levels L0 -> L1 -> L2 ... each ~10x larger; tombstones mark deletes.
Write-optimised: sequential I/O; pay in compaction + read amplification.
```

## How it works

**Write path.** A write is appended to a write-ahead log (for crash recovery), inserted into the memtable (often a skiplist), and acknowledged. When the memtable reaches its size threshold (e.g. 64–256 MB), it is frozen and flushed as a new SSTable: sorted key–value pairs in blocks, with an index block and a bloom filter. No existing file is modified — SSTables are immutable, which simplifies concurrency and crash recovery.

**Read path.** A point lookup checks the active memtable, any frozen memtables awaiting flush, then SSTables newest-first. Each SSTable's bloom filter answers "definitely not here" for most files, so typically only one file's data block is read. Range scans merge iterators across memtable and SSTables, deduplicating by taking the newest version of each key — correct but more CPU than a B-tree leaf walk.

**Compaction strategies.** Compaction merges SSTables, dropping overwritten versions and tombstones (deletion markers), and is where the three amplifications trade off:

- **Leveled compaction** (RocksDB default, Cassandra LCS): files organised into levels, each level ~10x the previous, non-overlapping within a level. Reads touch few files (low read amplification), but data is rewritten many times as it moves down levels (high write amplification, often 10–30x).
- **Tiered / size-tiered compaction** (Cassandra STCS): merge files of similar size when enough accumulate. Lower write amplification, but many overlapping files means higher read amplification and more space held by stale versions (space amplification).

```
write amplification  = bytes written to disk / bytes written by user
read amplification   = files/blocks read per logical read
space amplification  = disk bytes used / live data bytes
Pick two: compaction strategy chooses which one you suffer.
```

**Tombstones and deletes.** A delete writes a tombstone entry; the old value disappears only when compaction merges the files containing both. Until then, reads must skip tombstoned rows, and a workload with heavy deletes/updates can accumulate tombstone debt that slows scans — a classic Cassandra operational pain. TTL expiry creates tombstones too.

**Tuning knobs that matter:** memtable size (bigger = fewer, larger flushes, more memory), bloom filter bits per key (~10 bits ≈ 1% false positives), block cache size, compaction throughput throttling so background merging does not starve foreground traffic, and compression (LZ4/Zstd) which LSM files benefit from because they are written once, sequentially.

## Worked example (hypothetical)

Hypothetical: an event-ingestion service writes 100,000 events/sec of 500 bytes each = 50 MB/sec = 4.3 TB/day, keyed by `(device_id, timestamp)`, with reads mostly fetching the latest hour for one device. A B-tree would do 100,000 random page updates/sec. An LSM engine appends sequentially: memtables of 128 MB flush every ~2.5 seconds, compaction merges them in the background. With leveled compaction and write amplification of, say, 12x, the disks actually absorb 600 MB/sec of writes — the number you must provision SSD endurance and IOPS for, even though user writes are only 50 MB/sec. Reads for one device consult the memtable plus, thanks to bloom filters and level structure, roughly one SSTable per level. The design answer must quote both numbers: logical write rate and amplified physical write rate.

## Comparisons & trade-offs

| Dimension | LSM tree | B+tree |
|---|---|---|
| Write pattern | Sequential appends + compaction | Random in-place page updates |
| Point read | Memtable + bloom-filtered SSTables | 3–4 page descent |
| Range scan | Merge across files | Linked-leaf walk |
| Space | Stale versions until compaction | Dead tuples until vacuum |
| Deletes | Tombstones, reclaimed at compaction | Mark dead, reclaimed by vacuum |
| Best fit | Write-heavy, append-mostly | Read-heavy, mixed OLTP |

## Failure modes & traps

- **Compaction falling behind:** if flushes outpace merging, SSTable count explodes, reads slow, disk fills — the LSM death spiral. Monitor pending compaction bytes.
- **Tombstone storms:** mass deletes or short TTLs leave scans wading through dead entries; design partition keys so expiry drops whole files where possible.
- **Write amplification surprise:** provisioning disks for logical write rate and discovering compaction needs 10x+ the IOPS/endurance.
- **Read-your-writes confusion:** reads do see memtable writes immediately in most engines, but replicas and consistency levels are a separate axis — do not conflate storage engine with replication.
- **Huge values:** large blobs inflate compaction cost; store blobs in object storage and keep pointers in the LSM store.
- **Unbounded range scans** across many SSTables burn CPU merging; bound scans by partition key design.

## Interview follow-ups

**Q: Why is LSM write-fast but read-slower than B-tree?** A: Writes are sequential appends to memtable/WAL; reads may check several immutable files, mitigated by bloom filters and compaction keeping file count low.

**Q: Leveled vs tiered compaction?** A: Leveled bounds read amplification with non-overlapping levels at high write amplification; tiered writes less but reads check more overlapping files and space amplification grows.

**Q: How do deletes work?** A: A tombstone shadows older versions; physical removal happens when compaction merges the relevant files, so delete-heavy workloads need compaction headroom.

**Q: What are the three amplifications?** A: Write, read, and space amplification; compaction strategy and tuning trade them against each other, and you cannot minimise all three at once.

**Q: Where does the WAL fit?** A: The memtable is volatile, so writes hit the WAL first; after a crash, replaying the WAL rebuilds the memtable, and flushed SSTables no longer need their WAL segments.

## Cheat sheet

- Memtable (sorted, in RAM) → flush → immutable SSTables → background compaction.
- Bloom filters make point reads check ~1 file; scans merge many.
- Leveled = read-optimised, write-heavy; tiered = write-optimised, read-heavier.
- Provision for amplified writes; watch compaction debt and tombstones.

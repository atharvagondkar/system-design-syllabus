---
title: B-tree indexes: structure, fanout, range scans
group: 5 · Databases
order: 82
---
# B-tree indexes: structure, fanout, range scans

> 5.1 Relational internals · Priority P0
## Definition

A B-tree index — in practice almost always a B+tree — is a balanced, high-fanout search tree stored in fixed-size pages (defaults: 8 KB in Postgres, 16 KB in InnoDB; both configurable) that maps sorted keys to row locations. Internal pages hold separator keys and child pointers; leaf pages hold the actual index entries in key order, linked left-to-right so range scans walk the leaves sequentially. Fanout of hundreds means even billions of rows need only 3–4 levels, so a point lookup costs 3–4 page reads, most of them cached. It is the default index because it serves equality, range, ordering, and prefix queries with one structure.

## Intuition

Think of a phone book engineered for disk: each page does not list one name but hundreds of guideposts telling you which section to open next, so you narrow down in a few page turns instead of flipping linearly. The fanout is the whole trick — because a page holds hundreds of keys, tree height grows logarithmically with a huge base, and the top levels stay permanently in the buffer pool. The linked leaves are the second trick: once you find the first key of a range, the rest are neighbours, so `WHERE created_at BETWEEN ...` or `ORDER BY created_at LIMIT 50` reads sequentially instead of hopping around.

## Diagram

```text
B+tree index (pages, high fanout):
              [ 50 | 100 ]
             /     |      \
       [10|30]  [60|80]  [120|150]     <- internal: separator keys
          |        |          |
       leaf pages linked left-to-right: range scan = walk leaves
Lookup: root -> leaf in ~3-4 page reads; fanout hundreds per page.
```

## How it works

**Structure and fanout.** For a page of size P with key+pointer entries of size E, fanout f ≈ P/E. With 8 KB pages and ~16-byte entries, f ≈ 500. Height h satisfies f^h ≥ N entries: 500^3 = 125 million, 500^4 = 62.5 billion. So a 100-million-row index is about 3 levels deep; the root and internal pages are tiny and cached, making a lookup effectively one or two real I/Os, often zero if the leaf is cached too.

```
lookup(key):
  page = root
  while page is internal:
      page = child chosen by binary search over separator keys
  binary-search leaf page for key -> row pointer (heap TID / PK)
range scan: find first leaf, then follow leaf links until key > upper bound
```

**Clustered vs secondary.** In InnoDB, the primary-key B+tree is clustered: leaf pages contain the whole row, so PK lookup is one tree descent and PK range scans read rows in order. Secondary indexes store the PK in their leaves, so a secondary lookup descends the secondary tree then the clustered tree — the "double lookup" — unless the index is covering. Postgres uses a heap plus separate indexes storing tuple IDs; all indexes are secondary in that sense, and heap fetches can dominate cost when visibility checks force them.

**Covering and composite indexes.** A covering index includes every column a query needs (`INCLUDE` columns in Postgres), enabling index-only scans that skip the heap/table entirely. Composite index column order follows the leftmost-prefix rule: index on `(a, b, c)` serves queries filtering on `a`, `a+b`, or `a+b+c`, and ordering by those prefixes, but not a filter on `b` alone. Equality columns first, then the range/order column, is the standard arrangement: `(status, created_at)` serves `status = ? ORDER BY created_at`.

**Write cost.** Every index must be maintained on insert/update: a table with 6 indexes does roughly 6 extra B-tree insertions per row write, plus WAL and page-split costs when a full leaf splits in two. Random-key inserts (UUIDv4 primary keys) scatter across leaves, causing splits and poor cache locality; time-ordered keys (sequences, UUIDv7, ULID) append at the right edge and keep the working set hot.

**Selectivity.** An index helps when it filters to a small fraction of rows. Low-cardinality columns (boolean, status with 3 values) often lose to a sequential scan unless combined with other columns or used as a partial index (`WHERE status = 'pending'`).

## Worked example (hypothetical)

Hypothetical: an orders table with 200 million rows, 8 KB pages, index entry ~24 bytes including overhead, so fanout ≈ 340 and height = 4 (340^3 ≈ 39M < 200M ≤ 340^4). Root plus level-2 pages: about 200M/340^2 ≈ 1,730 pages at the second level — trivially cached. A point lookup by order ID touches ~1 uncached leaf page. Query `WHERE customer_id = ? ORDER BY created_at DESC LIMIT 20` with a composite index `(customer_id, created_at DESC)` descends once, then reads 20 leaf entries in order — no sort, no scan. Without that index, the planner either scans 200M rows or uses a customer index then sorts; both are orders of magnitude slower. The cost side: adding this index to a table taking 5,000 inserts/sec adds 5,000 index insertions/sec and maybe 200M x 24B ≈ 4.8 GB of index — worth it for the query, but you would not add five more speculative ones.

## Comparisons & trade-offs

| Structure | Point lookup | Range/order | Write cost | Notes |
|---|---|---|---|---|
| B+tree | O(log_f N), ~3–4 pages | Excellent, linked leaves | Page splits, per-index upkeep | Default choice |
| Hash index | O(1) average | None | Similar upkeep | Equality only |
| LSM tree | Bloom + few SSTables | Good, merged runs | Sequential, compaction later | Write-optimised |
| BRIN (Postgres) | Block-range summary | Coarse ranges on correlated data | Tiny index | Huge append-only tables |
| Full table scan | O(N) | Sorted only if stored so | None | Wins at low selectivity |

## Failure modes & traps

- **Indexing everything:** write amplification, bloated storage, planner confusion; each index must earn its keep from a real query.
- **Wrong composite order:** `(created_at, customer_id)` does not serve per-customer history queries efficiently.
- **Function-wrapped columns:** `WHERE lower(email) = ?` cannot use a plain index on email; index the expression instead.
- **Random UUID primary keys in clustered indexes:** scattered inserts, page splits, fragmented leaves; prefer time-ordered IDs.
- **Ignoring bloat:** updates/deletes leave dead entries; vacuum/maintenance keeps index size and scan cost sane.
- **Assuming index = fast:** if the query returns 30% of the table, the planner correctly prefers a sequential scan.

## Interview follow-ups

**Q: Why B+tree over binary search tree?** A: Fanout matched to page size minimises I/Os: height 3–4 for billions of rows versus ~30 levels for a binary tree, each level a potential disk read.

**Q: Clustered vs secondary index?** A: Clustered stores the row in the leaf (InnoDB PK), secondary stores a pointer/PK and needs a second descent unless covering; Postgres heap+indexes makes every index secondary.

**Q: How do you design an index for `WHERE a=? AND b>? ORDER BY b`?** A: Composite `(a, b)` — equality column first, then range/order column — so one descent plus an ordered leaf walk answers it.

**Q: When does an index hurt?** A: Write-heavy tables (maintenance per index), low-selectivity queries, and oversized indexes evicting useful pages from the buffer pool.

**Q: Why are time-ordered IDs index-friendly?** A: Inserts append at the right edge, keeping hot pages cached and avoiding random page splits that UUIDv4 keys cause.

## Cheat sheet

- Fanout ~hundreds/page → height 3–4 for 10^8–10^10 rows; top levels always cached.
- Leaves sorted + linked: range scans and ORDER BY ... LIMIT are sequential walks.
- Composite order: equality columns, then range/order; leftmost-prefix rule.
- Covering indexes skip the heap; every extra index taxes writes.

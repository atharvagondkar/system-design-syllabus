---
title: Chunking, deduplication and content addressing
group: 8 · Storage & files
order: 166
---
# Chunking, deduplication and content addressing

## Definition
Chunking splits data into pieces; content addressing names each piece by a hash of its content (for example SHA-256), so identical chunks have identical names wherever they occur. Deduplication stores each unique chunk once and represents files as lists of chunk hashes. Content-defined chunking (CDC) chooses boundaries based on the data itself (rolling hash), so inserting bytes shifts only nearby chunks instead of every subsequent fixed-size chunk.

## Intuition
Syncing a 1 GB virtual-machine image after a 1 MB change should not re-upload 1 GB. If the file is a list of hashed chunks, the client asks which chunk hashes the server lacks and sends only those. Content addressing gives this for free: the name proves the content, duplicates are detected by name equality, and integrity verification is recomputing the hash.

## Diagram

```
[File] --> [CDC chunker] --> [chunk hashes] --> [Index: hash -> stored?]
                                                      | missing only
                                                      v
                                              [Chunk store (deduped)]
```

## How it works / Formal theory
Fixed-size chunking (say 4 MB blocks) is simple but fragile: inserting 1 byte at the front shifts every boundary, changing every hash. Content-defined chunking uses a rolling hash (Rabin fingerprint) over a sliding window; a boundary is declared when the hash matches a pattern, e.g. low 20 bits zero, giving average chunk size ~1 MB with min/max clamps:

```
boundary if (rolling_hash & mask) == 0    # mask bits -> avg chunk 2^bits bytes
chunk_id = SHA-256(chunk_bytes)
file = [chunk_id_1, chunk_id_2, ...] + metadata
```

Smaller chunks deduplicate better but inflate metadata: 1 TB at 64 KB average chunks is 16 million chunks; at 32 bytes per hash plus index overhead (~100 bytes/entry) the index is ~1.6 GB. At 1 MB chunks it is 1 million entries, ~100 MB, with somewhat worse dedupe. Systems: Git (content-addressed objects, packfile delta compression), IPFS (Merkle DAG of blocks), backup tools (restic, Borg — CDC + encryption + dedupe), Dropbox-style sync (fixed 4 MB blocks historically). Reference counting or mark-and-sweep garbage collection reclaims chunks no file references; this must race safely with concurrent uploads of the same chunk. Encryption interacts badly with dedupe across users: per-user keys make identical plaintext chunks hash differently, which is a privacy feature (convergent encryption restores dedupe but leaks equality).

## Worked example
Hypothetical: 500 employees each back up a 50 GB laptop image; images share an OS and application base. Naive storage is 25 TB. With 1 MB average CDC chunks, the shared base deduplicates to one copy; suppose unique data per laptop is 8 GB. Stored total ≈ 42 GB shared + 500 × 8 GB ≈ 4.04 TB, a 6.2× saving. Daily incrementals: each laptop changes 200 MB, but only changed chunks upload — with CDC, a small edit invalidates 1–2 chunks, so uploads are close to the true change size. The chunk index holds about 4 million entries; lookups during backup are batched (client sends hash list, server replies with missing set) to avoid a round trip per chunk.

Packing matters at the storage layer: millions of individual chunk objects in object storage incur per-request costs and listing pain, so backup systems pack many chunks into large pack files with an index mapping chunk hash to pack and offset. Deleting chunks then means rewriting packs that contain mostly-dead chunks, a compaction process scheduled when the dead fraction crosses a threshold, trading write amplification for reclaimed space.

## Comparisons & trade-offs

| Approach | Dedupe quality | Metadata | Shift resilience | Use |
|---|---|---|---|---|
| Fixed-size chunks | Good for aligned data | Low at large size | Poor | VM images, sync blocks |
| Content-defined chunking | Best | Depends on avg size | Excellent | Backup (restic/Borg) |
| Whole-file hash | Only identical files | Minimal | N/A | Photo dedupe, artifacts |
| Delta encoding | Excellent vs a base | Needs base management | Good | Git packs, software updates |

## Failure modes & traps
- Chunk size too small: index and per-chunk overhead (requests, metadata, encryption IVs) eat the savings.
- Hash collisions treated as impossible rather than negligible: use SHA-256, and for high-assurance stores verify on collision-suspicion paths.
- Garbage collection deleting a chunk concurrently being referenced by a new upload; needs grace periods or refcount transactions.
- Cross-user dedupe leaking information: uploading a file and seeing it deduplicate instantly reveals someone else has it.
- Compression after chunking vs before: chunk boundaries must be computed on plaintext for dedupe; compress each chunk for storage.
- Manifest loss: chunks without the file's chunk list are unrecoverable noise; manifests need the strongest durability.

## Interview follow-ups
**Q1: Design Dropbox-style sync for large files.** Chunk (fixed or CDC), hash, client sends manifest, server requests missing chunks, atomic manifest commit publishes new version; conflicts create conflicted copies or version branches.
**Q2: Why content-defined over fixed chunking for backups?** Insertions/deletions shift fixed boundaries and destroy dedupe; CDC boundaries resynchronise within a chunk or two.
**Q3: How do you pick average chunk size?** Balance dedupe ratio against index size and request count; ~256 KB–1 MB suits backups, larger for VM images, smaller for source code.
**Q4: Dedupe with end-to-end encryption?** Per-user keys kill cross-user dedupe (privacy win). Convergent encryption restores it but leaks file equality and enables confirmation attacks.

## Deep dive — derivations, edge cases and decision rules

### Chunk-size distribution and the dedupe/metadata frontier

Content-defined chunking declares a boundary when a rolling hash over a window of $w$ bytes matches a mask of $b$ bits, so chunk sizes follow a geometric distribution with mean near $2^b$ bytes — but the distribution is wide: about 37% of chunks exceed the mean, and without min/max clamps the tail produces both tiny chunks that waste index entries and huge chunks that dedupe poorly. Clamping to $[2^{b-2}, 2^{b+2}]$ is typical.

$$\text{index bytes} = \frac{eD}{\bar{C}}, \qquad \text{overhead fraction} = \frac{e}{\bar{C}}$$

The index cost derivation is unforgiving: for data $D$ and mean chunk $\bar{C}$, entries number $D/\bar{C}$, and at $e$ bytes per entry the index is $eD/\bar{C}$, i.e. an overhead fraction $e/\bar{C}$. With $e \approx 100$ bytes, 64 KB chunks cost 0.15% overhead in index bytes but $16$ million lookups per terabyte during backup, while 4 MB chunks cost almost nothing in index yet miss dedupe whenever edits are smaller than the chunk. The optimum sits where marginal dedupe saving equals marginal index and request cost, which empirically lands at 256 KB–1 MB for documents and backups, larger for VM images whose internal alignment already repeats at block granularity.

Shift resilience can be quantified: after a 1-byte insertion, CDC boundaries resynchronise once the rolling window contains only post-insertion bytes and a boundary pattern recurs, expected within about one mean chunk. Fixed chunking never resynchronises.

### Second worked example (hypothetical)

Hypothetical: a game studio versions 2 TB of build artifacts weekly, where each build changes about 3% of bytes, mostly in large texture files with small edits scattered inside. Whole-file storage of 52 weekly builds is 104 TB. With CDC at 1 MB mean chunks, the first build stores 2 TB; each subsequent build adds roughly the changed chunks — if edits touch 3% of bytes but invalidate about 5% of chunks, each build adds about 100 GB, so a year totals near $2 + 51 \times 0.1 \approx 7.1$ TB, a 15× saving. Sensitivity to chunk size: at 256 KB mean, changed-chunk fraction falls toward 3.5%, annual total near 5.6 TB, but chunk count quadruples to about 8 million per build manifest set and index lookups during ingest quadruple; at 4 MB mean, invalidation rises toward 9% and the year costs about 11 TB. If the studio instead stored builds as fixed 4 MB blocks, a single inserted byte early in a 10 GB texture archive would invalidate every following block and that week's increment could exceed 500 GB. The chosen design uses 512 KB CDC, packs chunks into 256 MB pack files, and compacts packs whose dead fraction exceeds 50%, accepting rewrite cost only where reclamation is large.

### Edge cases and failure analysis

Hash choice is a security decision: SHA-1 collisions are practical, so content addressing for adversarial inputs needs SHA-256 or BLAKE3, and systems that truncated hashes for index size must handle the birthday bound — $2^{64}$ chunks is unreachable, but a 64-bit truncated hash collides near $2^{32}$ chunks, which large backup systems genuinely approach. Garbage collection races are the classic data-loss path: a chunk uploaded but not yet referenced by a committed manifest looks dead to a mark-and-sweep collector, so grace periods longer than maximum upload duration, or refcounts updated transactionally with manifest commit, are mandatory. Dedupe across tenants leaks existence: instant upload completion reveals that someone else stores the same file, a confirmation attack that per-tenant encryption or dedupe domains mitigate. Manifests are the single point of catastrophic loss — chunks without manifests are noise — so manifests get stronger durability and versioning than chunk data.

### Decision rules

Pick mean chunk size so index overhead stays under about 1% of stored bytes while edits of interest span at least a few chunks. Use CDC whenever insertions or deletions occur inside files; fixed chunking only for naturally aligned block data. Cap delta-chain depth (Git-style, around 50) to bound reconstruction. Set GC grace periods above worst-case upload-plus-commit time. Never dedupe across trust boundaries without pricing the existence leak, and store manifests with replication or versioning beyond chunk durability.

### Sources

- [Git internals: Git objects](https://git-scm.com/book/en/v2/Git-Internals-Git-Objects)
- [IPFS documentation](https://docs.ipfs.tech/)

## Cheat sheet
- Chunk ID = hash of content; identical chunks deduplicate by name.
- CDC boundary: rolling hash matches mask; avg size ≈ 2^mask_bits.
- Index size = total_data / avg_chunk × per-entry overhead; smaller chunks cost metadata.
- File = manifest of chunk hashes; protect manifests most.
- GC via refcounts or mark-sweep with grace periods for concurrent uploads.
- Encryption per user prevents cross-user dedupe; convergent encryption leaks equality.

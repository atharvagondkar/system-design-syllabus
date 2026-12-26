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

## Cheat sheet
- Chunk ID = hash of content; identical chunks deduplicate by name.
- CDC boundary: rolling hash matches mask; avg size ≈ 2^mask_bits.
- Index size = total_data / avg_chunk × per-entry overhead; smaller chunks cost metadata.
- File = manifest of chunk hashes; protect manifests most.
- GC via refcounts or mark-sweep with grace periods for concurrent uploads.
- Encryption per user prevents cross-user dedupe; convergent encryption leaks equality.

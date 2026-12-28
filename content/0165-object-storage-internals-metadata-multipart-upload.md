---
title: Object storage internals: metadata, multipart upload
group: 8 · Storage & files
order: 165
---
# Object storage internals: metadata, multipart upload

## Definition
Object storage separates data from metadata: object bytes live on storage nodes (usually erasure-coded), while a metadata service maps each key to its location, size, checksum, version, storage class, and user metadata. Multipart upload splits a large object into parts uploaded independently and in parallel, then assembled by a completion call that atomically makes the whole object visible. S3, GCS (compose/resumable uploads), and Azure Blob (block blobs with Put Block / Put Block List) all implement variants.

## Intuition
Uploading a 4 GB video over a mobile connection as one request means one dropped connection restarts everything. Multipart upload turns it into, say, 400 independent 10 MB parts: failures retry one part, parts upload in parallel to fill bandwidth, and the object appears only when every part is present. Internally, the metadata index is the real database of the system; the bytes are comparatively dumb.

## Diagram

```
[Client] --presigned URLs--> [Object storage: parts 1..N]
   |                               |
   +-- create/complete --> [App + metadata DB] --> [Object: key->parts]
```

## How it works / Formal theory
S3 multipart: `CreateMultipartUpload` returns an upload ID; `UploadPart` (5 MB minimum part size except the last, up to 10,000 parts, so part size must grow for very large objects) returns an ETag per part; `CompleteMultipartUpload` lists parts and the service concatenates them logically — often without copying bytes, by recording a part manifest in metadata. `AbortMultipartUpload` discards parts; lifecycle rules should auto-abort incomplete uploads after N days or orphaned parts bill forever. The object's ETag for multipart uploads is an MD5 of part MD5s with a `-N` suffix, not a content MD5 — a classic integration bug. Metadata operations are the scaling constraint: the index is partitioned by key hash or prefix range, and request rates per prefix (S3 historically 3,500 PUT / 5,500 GET per second per prefix, now auto-scaling) mean key design with entropy in early characters still helps some systems. Versioning keeps prior object versions under the same key; delete markers hide rather than erase. Strong read-after-write consistency requires the metadata service to linearise writes, which modern S3/GCS do.

```
max object = parts(<=10,000) x part_size   -> 5 TB needs >=512 MB parts
upload time ≈ object_size / min(client_bw, parallelism x per-stream_bw)
retry cost   = one part, not the whole object
```

Presigned URLs delegate upload directly from client to storage with time-limited signatures, keeping application servers out of the data path; the app records intent in its database and confirms completion via callback or polling `HeadObject`.

## Worked example
Hypothetical: a 2 GB file uploads from a client with 50 Mbps effective bandwidth. Single-stream at 20 Mbps per connection takes about 800 seconds and any failure restarts it. Multipart with 16 MB parts gives 128 parts; 8 parallel streams saturate 50 Mbps, finishing in roughly 320 seconds, and a failed part retries 16 MB (~2.6 seconds). The service issues presigned URLs for each part, the client uploads directly to storage, then calls the app to complete. The app verifies part ETags and total size before completing, and a lifecycle rule aborts uploads incomplete after 24 hours. Storage cost of abandoned parts is otherwise invisible: 10,000 abandoned 2 GB uploads are 20 TB billed until someone notices.

## Comparisons & trade-offs

| Upload method | Parallelism | Resume | Max size | Notes |
|---|---|---|---|---|
| Single PUT | None | No | 5 GB (S3) | Simple, small objects |
| Multipart | Yes, per part | Per part | 5 TB | ETag is not content MD5 |
| Resumable (GCS) | Limited | Byte-range resume | 5 TB | Session URI based |
| Block blob (Azure) | Yes, per block | Per block | ~190 TB | Commit block list defines object |
| Presigned single PUT | None | No | 5 GB | Client-direct, app out of path |

## Failure modes & traps
- Incomplete multipart uploads billing indefinitely without lifecycle abort rules.
- Comparing multipart ETag to a locally computed MD5 and concluding corruption.
- Part size too small for the object: 10,000-part ceiling hit mid-upload of a huge file.
- Completing an upload with missing/duplicated parts, or completing twice from racing clients.
- Sequential keys (timestamps, incrementing IDs) creating hot metadata partitions in systems that partition by prefix.
- Trusting client-reported completion without verifying size/checksum server-side before marking the file available.
- Presigned URLs with excessive expiry or overly broad permissions leaked in logs.

## Interview follow-ups
**Q1: Design resumable upload for a 10 GB file on flaky mobile.** Multipart with presigned part URLs, client persists upload ID and completed parts, resumes missing parts, server verifies and completes; abort lifecycle for abandonment.
**Q2: Why is the metadata service the hard part?** It must linearise writes, serve list/get at huge request rates, and stay consistent while bytes are spread across nodes; data placement is comparatively easy.
**Q3: Object appears partially uploaded to readers — possible?** No: multipart completion is atomic; readers see the old object or the new one. Single PUT is likewise atomic.
**Q4: How do you verify upload integrity?** Per-part checksums (CRC32C/SHA256) validated by the service, plus whole-object checksum where supported; do not rely on multipart ETag.

## Deep dive — derivations, edge cases and decision rules

### Part sizing as an optimisation problem

Multipart upload has two failure costs pulling part size in opposite directions. Request overhead grows as object size divided by part size: for object $S$ and part $P$, there are $S/P$ requests, each with fixed latency and signing cost. Retry cost grows with $P$: a failed part retransmits $P$ bytes. If per-connection failure probability over one part's transfer is $q$, expected retransmitted bytes are roughly $qS$ regardless of $P$ in the simplest model, but the variance and the tail are what users feel — one failed 512 MB part on a 10 Mbps link is a 7-minute setback, while a failed 8 MB part is 6 seconds. $$P \approx \text{throughput} \times 15\ \text{s}, \qquad P \ge \frac{S}{10{,}000}, \qquad \text{parts} = \frac{S}{P}$$

Parallelism $n$ should satisfy $n \times \text{per-stream throughput} \approx \text{link throughput}$ with a small margin; beyond that, extra streams add contention and memory pressure — each in-flight part buffers up to $P$ bytes unless the client streams from disk — without adding speed.

Metadata scaling has its own arithmetic. Every part upload, completion, and head request hits the metadata service, so a workload uploading $10^6$ objects/day in 100 parts each generates $10^8$ metadata operations daily, about 1,160/sec average and several times that at peak, before reads. Key design determines how that load spreads: metadata partitions keyed by prefix range concentrate sequential keys (timestamps, incrementing IDs) onto one partition, while hash-partitioned indexes spread them but sacrifice efficient prefix listing.

### Second worked example (hypothetical)

Hypothetical: a film-production backup moves 75 GB camera cards to object storage over a location link measured at 300 Mbps with frequent drops. Choosing $P = 64$ MB gives about 1,200 parts; each part takes roughly 1.7 seconds at full rate single-stream, so 6 parallel streams saturate the link with headroom and a failed part costs under 2 seconds of retransmission. Expected completion is $75 \times 8 / 0.3 \approx 2{,}000$ seconds, about 33 minutes, versus a single PUT that restarts on every drop — if drops arrive as a Poisson process every 20 minutes, single-PUT success probability per attempt is $e^{-33/20} \approx 19\%$, and expected time balloons past 2.5 hours. Sensitivity: at 30 Mbps instead of 300, the same 64 MB part takes 17 seconds, still acceptable, but 512 MB parts would take 2.3 minutes each and a drop near a part's end wastes real time; adaptive sizing that re-measures throughput and shrinks parts on slow links wins. The application records the upload ID and completed part ETags in its database, so a laptop reboot resumes by listing parts server-side rather than trusting client state, and a lifecycle rule aborts uploads idle for 48 hours so abandoned cards do not bill as invisible storage.

### Edge cases and failure analysis

Completing with a part list that omits a part silently produces a truncated object — the service assembles exactly what you list — so the application must verify total size and, where available, the whole-object checksum before marking the upload ready. Two clients completing the same upload concurrently can race; one wins and the other errors, and idempotency tokens or a state check in the application database should decide which. Presigned part URLs expire independently, so a long upload needs URL refresh logic rather than one batch signed at the start. Versioning plus multipart interact awkwardly: completing over an existing key creates a new version, and aborting an upload never touches prior versions, which surprises cleanup scripts.

### Decision rules

Use multipart above roughly 100 MB or whenever resume matters, whichever comes first. Size parts for 5–30 seconds of transfer at measured throughput, respecting $P \ge S/10{,}000$. Cap parallelism at the point aggregate throughput plateaus, typically 4–16 streams. Always set a lifecycle abort for incomplete uploads, 1–7 days depending on client behaviour. Verify size and checksum server-side before publishing, and never treat the multipart ETag as a content hash.

### Sources

- [Amazon S3 documentation](https://docs.aws.amazon.com/AmazonS3/latest/userguide/Welcome.html)
- [Google Cloud Storage documentation](https://cloud.google.com/storage/docs)

## Cheat sheet
- Multipart: create → upload parts (≥5 MB, ≤10,000) → complete (atomic) or abort.
- Part size must scale: 5 TB object needs ≥512 MB parts.
- Multipart ETag = MD5 of part MD5s + `-N`; not a content hash.
- Lifecycle-abort incomplete uploads or pay for orphaned parts.
- Presigned URLs keep app servers out of the data path; verify server-side before publishing.
- Metadata index partitioning makes key entropy matter.

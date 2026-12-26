---
title: Large file upload/download design
group: 8 · Storage & files
order: 169
---
# Large file upload/download design

## Definition
Large-file transfer design moves files from hundreds of megabytes to terabytes between clients and storage reliably over unreliable networks, using chunked/multipart uploads, resumability, parallel streams, presigned URLs for direct-to-storage transfer, range requests for downloads, and CDN distribution for popular content. The application server orchestrates and authorises; it should not proxy the bytes.

## Intuition
A single HTTP request carrying 5 GB couples success to one connection surviving minutes or hours, and ties up a server socket and bandwidth for the duration. Splitting the file into independently acknowledged pieces converts failure from "start over" to "retry this piece", lets parallelism fill the pipe, and lets storage — built for bandwidth — terminate the data path while your servers handle only small control messages.

## Diagram

```
[Client] ==parallel parts==> [Presigned multipart upload] --> [Object]
   ^  resume: send missing parts only                            |
   +------------------ range GET / CDN download <----------------+
```

## How it works / Formal theory
Upload flow: client asks the API to initiate (auth, quota, metadata row in `uploading` state), receives an upload ID and presigned URLs for parts, uploads parts directly to object storage in parallel, then asks the API to complete; the API verifies part list, size, and checksum before marking the file ready. Chunk size balances overhead against retry cost: 8–64 MB is typical for large files; too small means thousands of requests and signing overhead, too large means painful retries on slow links. Adaptive sizing based on measured throughput is a refinement. Downloads use HTTP Range requests (`Range: bytes=start-end`, `206 Partial Content`) for resume and parallel segment fetching, plus `ETag`/`If-Range` to avoid mixing versions. Popular downloads go through a CDN with signed URLs or signed cookies for access control; origin shielding protects storage from thundering herds on cache misses.

```
transfer_time = size / effective_bandwidth
parallelism needed ≈ bandwidth_delay_product / per_stream_window
retry_cost = chunk_size / bandwidth   (not whole file)
```

Integrity: per-chunk checksums (CRC32C is hardware-accelerated) verified by storage, whole-file hash verified at completion. Progress and resume state persist client-side (upload ID, completed part ETags) so an app restart resumes instead of restarting. Rate limiting and concurrency caps per user prevent one client saturating shared egress; resumable protocols like tus standardise the offset-based variant.

## Worked example
Hypothetical: a creator uploads a 20 GB video on a 100 Mbps connection. Ideal time is 20×8/0.1 = 1,600 seconds (~27 minutes). Single-stream TCP achieving 40 Mbps would take ~67 minutes. With 32 MB parts (640 parts) and 8 parallel streams reaching 92 Mbps aggregate, time falls to ~29 minutes. If the connection drops at 90%, resume re-sends at most the in-flight parts (~256 MB) instead of 18 GB. Downloads of the processed video: 1 million viewers × 500 MB average watched = 500 PB egress; served from object storage directly at a hypothetical $0.05/GB that is $25 million, versus CDN delivery at a fraction of that with 95%+ cache hit ratio — the reason distribution, not storage, dominates media economics.

Bandwidth estimation should include the last mile honestly: advertised connection speeds, Wi-Fi contention, and mobile variability mean effective throughput is often half the headline rate. Designs that adapt concurrency and chunk size to measured throughput, and that show progress based on acknowledged bytes rather than bytes sent into a socket buffer, feel dramatically more reliable even at the same average speed, because they never promise completion that the network has not confirmed.

## Comparisons & trade-offs

| Approach | Resume | Parallel | Server load | Fits |
|---|---|---|---|---|
| Single PUT through app | No | No | Bytes proxied by app | Small files only |
| Presigned single PUT | No | No | Control only | Files < ~100 MB |
| Multipart presigned | Per part | Yes | Control only | Large uploads |
| tus resumable protocol | Byte offset | Limited | Server terminates | When storage lacks multipart |
| Range download + CDN | Yes | Segmented | Edge-served | Popular large downloads |
| P2P/hybrid distribution | Yes | Yes | Offloaded to peers | Software updates at huge scale |

## Failure modes & traps
- Proxying bytes through application servers: bandwidth, memory, and timeouts all scale with file size.
- No resume state persistence: closing the app restarts a 20 GB upload from zero.
- Chunk size fixed tiny (1 MB) for huge files: request overhead and the 10,000-part ceiling.
- Marking upload complete on client say-so without verifying size/checksum; corrupt files become visible.
- Signed URLs with long expiry shared publicly, bypassing access control and billing.
- Download resume mixing versions after the file changed: use ETag/If-Range validation.
- Ignoring egress costs in design; storage is cheap, delivery is not.

## Interview follow-ups
**Q1: Design upload for 10 GB files from mobile on flaky networks.** Multipart presigned parts, persisted resume state, adaptive part size/concurrency, server-side verification, abort lifecycle for abandoned uploads.
**Q2: How do you show accurate progress and ETA?** Track acknowledged bytes (completed parts plus in-flight estimates), smooth throughput with an EMA, and be honest about uncertainty.
**Q3: A file must be downloadable only by its owner, via CDN.** Signed URLs/cookies with short expiry, token bound to path and expiry, origin access restricted to the CDN.
**Q4: Upload completes but processing later finds corruption. Prevention?** Per-part checksums enforced by storage plus whole-file hash check at completion before marking ready.

## Cheat sheet
- App orchestrates, storage terminates bytes: presigned multipart uploads.
- Chunk 8–64 MB; retry cost = one chunk, parallelism fills bandwidth.
- Persist resume state client-side; verify size/checksum server-side at completion.
- Downloads: Range requests + ETag validation; CDN for popular content.
- Egress dominates media cost; cache hit ratio is an economic metric.
- Abort incomplete uploads via lifecycle rules.

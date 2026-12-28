---
title: File sync / Drive family
group: 16 · Case playbooks & pattern recognition
order: 329
---
# File sync / Drive family

## Prompt, objective, constraints
Design file sync/storage (Drive/Dropbox family): users upload files, sync across devices, share with others, access version history, work offline. Objective: chunking and deduplication, metadata consistency, sync protocol, conflict handling. Constraints: files up to GBs on unreliable networks; sync must be bandwidth-efficient (delta/chunk-level); sharing permissions are security-critical; offline edits on two devices must reconcile without silent data loss.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| device sync client |     | chunk + hash       |     | object store +     |
|                    | --> | manifest           | --> | metadata           |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- conflict resolution ----+
```

## Clarifying questions
Max file size, total storage per user, file count? Sync latency expectation? Version history retention? Sharing model: links, per-user permissions, org controls? Offline support and conflict policy? Search/preview/collaboration in scope? Encryption: at rest, in transit, end-to-end?

## Structure
Client: watcher, chunker (content-defined chunking), local metadata DB, sync engine. Server: metadata service (file tree, versions, permissions), block store (object storage, content-addressed), notification channel for changes (long-poll/WebSocket), sharing/auth service, preview/thumbnail pipeline, search index.

## Quantified model solution
Hypothetical: 100M users, average 10 GB stored → 1 exabyte logical before dedupe/compression — the point is tiering and dedupe economics, so assume a smaller service tier for arithmetic: 10M users × 5 GB = 50 PB logical. Chunking: content-defined chunks averaging 4 MB (rolling hash boundaries) so small edits invalidate few chunks; each chunk addressed by SHA-256 hash. Deduplication across users/versions commonly saves 30-60% on shared/versioned content; compression saves more on documents. Upload protocol: client sends chunk hashes first; server replies which are missing; only missing chunks transfer (resumable, parallel). A 1 GB file with a 1 MB edit re-uploads a few chunks, not the file.

Metadata: per-user file tree with version vectors; each file version is a manifest of chunk hashes. Metadata operations (rename, move, share) are small transactions in a sharded relational/KV store; content lives in object storage. Sync protocol: client presents last-seen change cursor; server streams changes since cursor; long-poll notification wakes idle clients. Conflicts: two offline edits to the same file produce two versions; policy keeps both (conflicted copy) or last-writer-wins for low-value files — never silently discard. Sharing: permission checks server-side on every metadata/content fetch; shared links are unguessable, expiring, revocable tokens; chunk-level dedupe must not leak existence of files to other users (confirm-before-upload or per-user encryption trade-offs).

Bandwidth: delta sync plus compression; LAN sync optional. Storage tiering: hot chunks on standard object tier, cold versions to archive tiers with retrieval latency disclosed.

Previews and search are derived-data pipelines over the metadata/content split: thumbnailers, text extraction, and OCR run asynchronously on new versions, writing to an index keyed by file ID with permission filtering at query time so search never leaks unshared files. Storage economics need per-user quotas, trash retention with delayed purge, and legal-hold overrides that suspend deletion. Client performance matters as much as server design: selective sync for huge accounts, placeholder files fetched on demand, and bandwidth throttling so sync does not saturate a home connection. Migration/import tooling and export completeness are trust features users evaluate before committing their archive.

## Comparisons & trade-offs
| Choice | Wins when | Loses when |
|---|---|---|
| Content-defined chunking | edit-efficient delta sync | client complexity |
| Fixed-size blocks | simplicity | insert shifts all boundaries |
| Whole-file upload | tiny files, simplicity | bandwidth, resume cost |
| Cross-user dedupe | storage savings | privacy/existence leaks |
| Per-user encryption | privacy | dedupe impossible, recovery hard |
| Conflicted copies | no data loss | user confusion |
| Last-writer-wins | clean UX | silent loss |
| Central metadata DB | consistency, sharing | scale ceiling, sharding needed |

## Scaling and cloud mapping
Metadata sharded by user/namespace; block store is object storage with CDN for shared/public downloads; change notifications via pub/sub. AWS: S3, DynamoDB/Aurora metadata, SQS/EventBridge, CloudFront. GCP: Cloud Storage, Spanner/Firestore metadata, Pub/Sub, Cloud CDN. Azure: Blob storage, Cosmos DB, Service Bus, Front Door. Multi-region: metadata home region per user, blocks replicated asynchronously; sync continues read-only or queued during region loss, stated explicitly.

## Failure modes & traps
Metadata/content divergence: manifest points to missing chunks — write chunks before committing manifest, garbage-collect orphans. Sync loops re-uploading the same change between devices — origin IDs and version vectors. Permission check cached too long after unshare. Dedupe existence oracle letting attackers probe whether a file exists. Clock-based conflict resolution losing edits. Version history storage unbounded — retention policy and cold tiering.

## Interview follow-ups
**Q: 10 GB file, flaky network?** A: Chunked resumable upload, per-chunk checksums, parallel streams, missing-chunk negotiation.
**Q: Same file edited offline on two devices?** A: Version vectors detect concurrency; keep both as conflicted copies or merge for structured formats.
**Q: Share link security?** A: Unguessable token, expiry, password option, revocation, download rate limits, audit.
**Q: Metadata scale?** A: Shard by namespace, cache hot trees, separate content path so metadata stays small.
**Q: Ransomware encrypts synced files?** A: Version history with retention lock, anomaly detection on mass change, point-in-time restore.

## Rubric & closing
Strong answers chunk with content-defined boundaries, negotiate missing chunks, separate metadata from content, and define conflict policy. Closing: "Files are split into content-addressed chunks; clients upload only chunks the server lacks, and a versioned manifest commits atomically after content lands. Metadata — tree, versions, permissions — lives in a sharded store checked on every access, while sync streams changes by cursor and conflicts keep both copies. Dedupe and tiering control storage cost, and sharing tokens are expiring and revocable."

## Deep dive — derivations, edge cases and decision rules

Chunk size balances delta efficiency against manifest and request overhead. For a file of size $F$ split into chunks of average size $c$, the manifest holds about $F/c$ hashes. With $32$-byte hashes plus metadata, say $48$ bytes per entry, manifest size is roughly $48F/c$. Smaller chunks localise edits and improve deduplication, but increase hash computation, metadata operations, and per-chunk request overhead:

$$\text{overhead ratio}\approx\frac{48}{c}+\frac{\text{fixed cost per chunk}}{c}$$

Content-defined boundaries add another effect: after an insertion, boundaries resynchronise, so only nearby chunks change. Fixed-size blocks do not resynchronise, and one inserted byte can shift every later block, destroying dedupe for the rest of the file. The optimum chunk size therefore depends on edit pattern and file type, not just total storage.

Take an architecture studio syncing $2{,}000$ project files averaging $800$ MB, mostly CAD and rendered images. At $4$ MB average chunks, each file has about $200$ chunks and a manifest near $9.6$ KB, trivial beside the content. Dropping to $256$ KB chunks gives about $3{,}200$ chunks and a $154$ KB manifest; still small, but a full verification pass now makes sixteen times as many metadata checks. If a typical save changes $3$ MB scattered across the file, $4$ MB content-defined chunks might re-upload $8$ to $16$ MB, while $256$ KB chunks might re-upload $3$ to $5$ MB. Sensitivity depends on link speed: on a $20$ Mbps site connection, saving $10$ MB saves four seconds per save, worthwhile across hundreds of daily saves; on gigabit fibre, metadata latency and client CPU dominate. Already-compressed renders gain little from smaller chunks because tiny edits rewrite large compressed regions, whereas uncompressed project files benefit greatly.

Edge cases include a file being written while it is chunked, producing a manifest that never existed as a coherent version. Ransomware can encrypt files faster than version retention notices, and sync faithfully propagates the damage. A shared folder member may delete content for everyone if permissions conflate edit and administer rights. Hash collisions are negligible with a strong hash, but a malicious client can claim to possess chunks it does not, poisoning dedupe unless possession is proven or content is verified on first upload. Placeholder files can trigger mass downloads when antivirus or backup software touches every path.

Choose parameters by workload evidence. If files are large and edits are localised, then use content-defined chunking with sub-megabyte targets despite manifest growth. If content is already compressed or encrypted, then use larger chunks because delta locality is poor. If a save is in progress, then snapshot or wait for quiescence before committing a manifest. If mass-change velocity exceeds a threshold, then pause propagation and offer point-in-time rollback before overwriting history. If dedupe crosses trust boundaries, then require proof of possession or accept the existence-leak trade-off explicitly.

Sync correctness can be tested with property-based simulations that generate random edits, renames, deletions, offline periods, and device restores, then assert that no acknowledged version disappears. The studio workload is a good stress case because large files make naive retries expensive and shared folders multiply actors. A simulation with $50$ simulated devices editing overlapping project trees can reveal cursor bugs that unit tests miss, such as a rename racing a delete or a restored laptop re-uploading stale chunks as a new version. Measure convergence time, conflicted-copy rate, bytes transferred per edit, and manifest commits rejected due to missing chunks. Sensitivity to clock skew should be tested explicitly by offsetting device clocks by hours; version vectors and server sequence numbers must make the outcome independent of wall time. Keep an audit trail of manifest lineage so support can explain which device created a conflict and when.

### Sources
- [Amazon S3 multipart upload](https://docs.aws.amazon.com/AmazonS3/latest/userguide/mpuoverview.html)
- [IPFS content addressing](https://docs.ipfs.tech/concepts/content-addressing/)

## Cheat sheet
- Content-defined chunks ~4 MB, SHA-256 addressed; upload missing only.
- Manifest commits after chunks durable; orphan GC cleans failures.
- Metadata sharded by namespace; permissions checked server-side always.
- Sync by change cursor + long-poll wake-up; version vectors for conflicts.
- Conflicted copies over silent loss; retention + cold tiering for versions.

## Primary sources


- AWS Documentation, Choosing an AWS compute service (EC2, Lambda, ECS/EKS, Fargate, Batch): https://docs.aws.amazon.com/decision-guides/latest/decision-guides/choosing-aws-compute-service.html?tag=sekin0c-20
- Google Cloud Documentation, Select a managed container runtime environment (Cloud Run incl. functions, GKE Autopilot): https://cloud.google.com/architecture/select-managed-container-runtime-environment
- Microsoft Learn, Comparing AKS with other Azure container options (AKS Automatic, Container Apps, Functions): https://learn.microsoft.com/en-us/azure/aks/compare-container-options-with-aks
- Google Cloud Documentation, Gemini Enterprise Agent Platform name changes (Vertex AI -> Agent Platform, Agent Engine -> Agent Runtime, Vertex AI Search -> Agent Search, Vector Search 2.0 -> Agent Retrieval): https://cloud.google.com/gemini-enterprise-agent-platform/vertex-ai-name-changes
- Microsoft Learn, What is Foundry IQ? (Azure AI Search is now Foundry IQ; agentic retrieval): https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/what-is-foundry-iq

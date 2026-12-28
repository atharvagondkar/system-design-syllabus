---
title: Blob metadata design and hot/cold tiering
group: 8 · Storage & files
order: 168
---
# Blob metadata design and hot/cold tiering

## Definition
Blob systems split each large binary object (photo, video, backup) from its metadata record: owner, size, content type, checksum, storage location/tier, access timestamps, and state. Bytes live in object storage; metadata lives in a database designed for lookup by ID and queries by owner. Hot/cold tiering moves bytes between storage classes — hot (frequent access, higher $/GB), infrequent-access, archive (cheapest, retrieval in minutes to hours) — based on age and access patterns, via lifecycle policies.

## Intuition
The metadata row is the product: it answers "whose file, may they read it, where is it, is it ready" in milliseconds, while bytes are fetched only after those checks. Tiering exploits the empirical rule that access probability decays sharply with age: most photos are viewed in the first days, then almost never. Paying hot prices forever for bytes nobody reads is pure waste; paying archive retrieval latency for a viral video is a user-facing failure.

## Diagram

```
[Upload] --> [Blob bytes: object storage]   [Metadata DB: owner/tier/state]
                    |  age + access policy          |
                    v                               v
             [Hot -> IA -> Archive]          [Lookup / lifecycle rules]
```

## How it works / Formal theory
A typical metadata schema: `blob_id` (primary key, random or snowflake), `owner_id` (indexed), `bucket/key`, `size_bytes`, `sha256`, `content_type`, `storage_class`, `state` (uploading/ready/deleted), `created_at`, `last_accessed_at`, `version`. Writes follow a state machine: create metadata in `uploading`, client uploads bytes to a staging key, server verifies size/checksum, flips to `ready` — readers only see `ready` blobs, so partial uploads are invisible. Deletion is two-phase: mark deleted (metadata), asynchronously delete bytes, so a crash cannot leave a visible record pointing at missing bytes. Tiering policies combine age and access:

```
if age > 90d and accesses_30d == 0: -> infrequent access
if age > 365d and accesses_90d == 0: -> archive (retrieval minutes-hours)
minimum storage duration charges (e.g. 30/90/180 days) punish early moves/deletes
```

Access tracking must be sampled or aggregated — updating `last_accessed_at` on every read turns reads into writes and creates hot rows. S3 Intelligent-Tiering automates movement based on observed access for a small per-object monitoring fee, with archive tiers optional. Retrieval from archive (Glacier Flexible/Deep Archive) takes minutes to 12+ hours depending on tier and costs per GB retrieved, so tiering decisions need a break-even: savings per GB-month versus expected retrieval cost and latency penalty.

## Worked example
Hypothetical: 2 PB of user media. Access analysis: 85% of reads hit objects younger than 30 days; objects older than a year get 0.1% of reads but are 60% of bytes. Keeping everything hot at a hypothetical $0.023/GB-month costs about $47,000/month. Tiering objects in the 90-day–1-year band with no recent access (50% of bytes) to infrequent-access at $0.0125 and >1 year untouched (35%) to archive at $0.004 gives roughly: 15% hot $7,050 + 50% IA $12,800 + 35% archive $2,870 ≈ $22,700/month, saving about half. A restore event touching 10 TB from archive at a hypothetical $0.02/GB retrieval costs $200 plus hours of latency — acceptable for the rare legal/compliance fetch, unacceptable if a product feature suddenly resurfaces old media, which is why resurfacing features should pre-warm tiers.

Versioning and soft-delete windows interact with tiering: retained old versions and recently deleted blobs also occupy tiers and incur minimum-duration charges. Lifecycle rules should therefore cover current versions, non-current versions, and delete markers explicitly, expiring each on its own schedule, or the savings from tiering live data leak away through forgotten versions nobody can see in the product.

## Comparisons & trade-offs

| Tier | $/GB-month shape | Retrieval | Min duration | Fits |
|---|---|---|---|---|
| Hot/standard | Highest | Milliseconds | None | Active media, app data |
| Infrequent access | ~55% of hot | Milliseconds | 30 days | Backups, older media |
| Archive flexible | ~15–20% | Minutes–hours | 90 days | Compliance, DR copies |
| Deep archive | ~4% | 12–48 hours | 180 days | Rarely-touched archives |
| Intelligent tiering | Auto + monitoring fee | Varies | Per tier | Unknown access patterns |

## Failure modes & traps
- Metadata in the same store as bytes with no index by owner: "list my files" becomes a bucket scan.
- Updating last-accessed on every read, creating write hot spots and replication load.
- Tiering by age alone, archiving a still-viral old object; include access signals.
- Minimum-duration and retrieval fees making aggressive tiering more expensive than hot storage for churny data.
- Small objects in archive tiers: per-object overhead and minimum billable size (128 KB in some tiers) dominate.
- Deleted metadata but orphaned bytes billing forever because async cleanup lacks reconciliation.

## Interview follow-ups
**Q1: How do you make uploads atomic from readers' view?** Metadata state machine: uploading → verify → ready; readers filter on ready. Bytes may exist before visibility.
**Q2: Design tiering for a photo service.** Age + access-based lifecycle, pre-warm on resurfacing features (memories), sample access tracking, respect minimum durations.
**Q3: Metadata DB is the bottleneck at 100k reads/sec. Levers?** Cache hot metadata, shard by blob_id/owner, keep metadata rows small, serve bytes via CDN so metadata reads happen once per session.
**Q4: How do you find orphaned bytes?** Periodic reconciliation listing bucket keys against metadata, with grace periods for in-flight uploads.

## Deep dive — derivations, edge cases and decision rules

### The tiering break-even, derived

Tiering is an expected-value calculation per object. Keeping an object of size $S$ GB in hot storage costs $S \cdot p_h$ per month; moving it to a colder tier costs $S \cdot p_c$ plus expected retrieval cost $q \cdot S \cdot p_r$, where $q$ is the probability of retrieval in a month and $p_r$ the per-GB retrieval fee, plus any minimum-duration penalty if the object is deleted or moved again early.

$$\text{cold wins when} \quad q < q^* = \frac{p_h - p_c}{p_r}$$

Cold wins when $q < (p_h - p_c)/p_r$. With hypothetical $p_h = 0.023$, $p_c = 0.004$, and $p_r = 0.02$ dollars, the threshold is $q < 0.95$ — archive wins unless retrieval is almost certain monthly, which is why aggressive tiering usually pays. But latency is not in that equation: if retrieval delay breaches a product SLO, the effective $p_r$ includes churn or support cost and can exceed the storage saving by orders of magnitude.

Metadata design has parallel arithmetic. A metadata row of 500 bytes for $10^9$ blobs is 500 GB before indexes; secondary indexes by owner and by state can double or triple that. Lookup load concentrates on hot blobs, so caching metadata with short TTLs absorbs most reads, but the cache must respect state transitions — serving a cached ready state after deletion, or a stale tier after archival, produces errors users see.

### Second worked example (hypothetical)

Hypothetical: a legal-document platform holds 300 TB across 60 million documents averaging 5 MB, with strict retention and rare but urgent retrieval when litigation starts. Everything hot at \$0.023/GB-month costs about \$6,900/month. Analysis shows 70% of bytes untouched for over a year. Moving that 210 TB to archive at \$0.004 and 20% to infrequent-access at \$0.0125 leaves 10% hot: monthly cost becomes roughly $30{,}000 \times 0.023 + 60{,}000 \times 0.0125 + 210{,}000 \times 0.004 = 690 + 750 + 840 = \$2{,}280$, saving about \$4,600/month. The catch is a litigation hold event retrieving 5 TB from archive: retrieval fees near \$100 are trivial, but a 12-hour restore against a 4-hour court deadline is not, so documents under active matters are pinned hot by a legal-hold flag in metadata that lifecycle rules must respect — tiering policy reads metadata, not just age. Sensitivity: if retrieval probability for year-old documents rises from 0.1% to 5% monthly because of a regulatory audit, expected retrieval fees stay small but restore-queue contention and deadline risk dominate, and the correct response is pre-warming the audited subset to infrequent-access, whose millisecond retrieval removes the deadline risk for a modest premium.

### Edge cases and failure analysis

Lifecycle rules act asynchronously and eventually; an object marked for archival may still be hot when a user reads it, and billing follows actual tier, so cost forecasts lag policy changes by days. Minimum billable sizes punish archiving tiny objects: a 10 KB object billed as 128 KB in archive can cost more than hot storage of its true size. Versioning multiplies everything — non-current versions tier and bill independently, and a bucket with versioning and no non-current expiration quietly accumulates the entire history at whatever tier rules dictate. Metadata/object divergence is the systemic risk: bytes deleted but metadata ready yields user-facing errors, metadata deleted but bytes present yields silent billing, and only periodic reconciliation listing keys against metadata, with grace periods for in-flight uploads, bounds both. Finally, tiering by age alone archives the one old object a product feature is about to resurface, so launches that resurface old content must pre-warm.

### Decision rules

Tier by measured retrieval probability against the break-even $q^* = (p_h - p_c)/p_r$, adjusted upward for latency-sensitive classes. Never archive objects below the minimum billable size individually; pack or keep them in infrequent-access. Pin legally held or deadline-bound objects out of lifecycle rules via metadata flags. Sample access tracking at 1% or aggregate counters rather than writing per read. Reconcile metadata against bucket listings weekly, and expire non-current versions and restored copies explicitly.

### Sources

- [Amazon S3 documentation](https://docs.aws.amazon.com/AmazonS3/latest/userguide/Welcome.html)
- [Google Cloud Storage documentation](https://cloud.google.com/storage/docs)

## Cheat sheet
- Metadata row = identity, ownership, state, location, tier; bytes in object storage.
- State machine uploading→ready→deleted; two-phase delete with async byte cleanup.
- Tier by age + access; respect minimum-duration and retrieval fees.
- Sample access tracking; never write metadata on every read.
- Archive retrieval is minutes–hours and billed per GB.
- Reconcile bucket vs metadata to catch orphans.

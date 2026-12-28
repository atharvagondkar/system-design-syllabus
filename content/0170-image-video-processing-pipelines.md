---
title: Image/video processing pipelines
group: 8 · Storage & files
order: 170
---
# Image/video processing pipelines

## Definition
A media processing pipeline transforms uploaded originals into delivery-ready derivatives: image resizes/crops in multiple sizes and formats (WebP/AVIF/JPEG), video transcodes into adaptive-bitrate renditions (HLS/DASH ladders of resolutions and bitrates), thumbnails, previews, and metadata extraction. It is an asynchronous, queue-driven system of CPU/GPU workers with the original stored immutably and derivatives regenerable.

## Intuition
Users upload one 4K video; viewers need 144p on a weak connection through 1080p on a TV, starting within a second. No single file serves all of them, and transcoding takes far longer than uploading. So upload completes fast, processing happens in the background, and the product shows a processing state until renditions are ready — publishing progressively as each rendition finishes, lowest first.

## Diagram

```
[Upload original] --> [Queue] --> [Transcode workers: ladder]
                                        |
                                        v
                          [Derivatives in object storage] --> [CDN]
```

## How it works / Formal theory
Flow: upload to object storage → event/queue → probe (ffprobe: duration, codecs, rotation) → plan renditions → transcode workers → package (HLS playlists + segments, or DASH manifest) → store derivatives → update metadata (ready) → CDN delivery. Video transcoding parallelises by splitting into chunks (e.g. 10-second segments or GOP-aligned pieces) transcoded independently then stitched — the approach used at large scale to turn hours into minutes. A typical ladder:

```
144p  ~200 kbps | 360p ~800 kbps | 720p ~2.5 Mbps | 1080p ~5 Mbps | 4K ~15-25 Mbps
storage per hour of 1080p source ≈ sum(ladder bitrates) x 3600 / 8
  ≈ (0.2+0.8+2.5+5) Mbps -> ~3.8 GB/hour for the ladder alone
```

Per-title/per-scene encoding chooses ladder points based on content complexity instead of fixed recipes, saving 20–40% bitrate. Images are cheaper: generate the size set (thumbnail, medium, large) and modern formats on upload, or transform on the fly at the CDN edge with caching (image CDN), trading origin compute for flexibility. Queues need priority lanes (a creator's premiere vs bulk backfill), idempotent jobs keyed by (asset, rendition, version) so retries are safe, and dead-letter handling for corrupt inputs. Moderation/classification (NSFW, copyright fingerprinting) often runs in the same pipeline before publication.

## Worked example
Hypothetical: 10,000 video uploads/day averaging 10 minutes of 1080p. Ladder storage per video ≈ 3.8 GB/hour × (1/6) ≈ 0.64 GB, so derivatives add 6.4 TB/day before lifecycle tiering of unwatched content. Transcode compute: encoding 1080p at roughly 1× realtime per core-class worker for the full ladder (all renditions, chunked in parallel), each video needs ~10 worker-minutes; daily demand is 100,000 worker-minutes ≈ 69 worker-days, so a fleet of ~100 workers at 70% utilisation, autoscaled on queue depth. Chunking into 30-second pieces lets a 10-minute video finish in about 1 minute of wall time using 20 workers in parallel. Images in the same product: 1 million uploads/day × 4 derivatives × 150 KB ≈ 600 GB/day of derivatives, generated in ~50 ms each — trivial compute, but storage lifecycle still matters.

Queue design shapes user experience as much as worker speed: separate lanes for interactive uploads versus bulk backfills, fair scheduling per creator so one bulk uploader cannot starve everyone else, and backpressure that sheds optional renditions (for example 4K) under overload while always producing a watchable version. Observability should track time-to-first-rendition and time-to-full-ladder as product metrics, not just worker CPU.

## Comparisons & trade-offs

| Strategy | Latency to viewable | Compute cost | Storage | Fits |
|---|---|---|---|---|
| Pre-transcode full ladder | Minutes (progressive) | High upfront | High | Popular/UGC video |
| Transcode on first view | Slow first view | Only watched content | Low | Long-tail archives |
| Just-in-time packaging/transcode | Seconds | Per-view, cached | Low | Large catalogues |
| Image transform at CDN edge | First-hit delay | Edge compute | Cache only | Images, many sizes |
| Client-side resize before upload | Immediate | User device | Low | Profile photos, constrained upload |

## Failure modes & traps
- Synchronous processing in the upload request: timeouts and a terrible upload experience.
- No idempotency: retried jobs overwrite derivatives mid-read or duplicate work.
- Poison inputs (corrupt or malicious files) crashing workers repeatedly; sandbox decoders, cap resources, DLQ after N attempts.
- Fixed ladder for all content wasting bitrate on simple content and starving complex scenes.
- Derivatives treated as precious: they should be regenerable from originals, so lifecycle can delete cold renditions.
- Metadata marked ready before all renditions exist, causing player errors on missing segments.
- Ignoring audio, subtitles, rotation metadata, and HDR tone-mapping edge cases.

## Interview follow-ups
**Q1: How do you make a video watchable in under a minute after upload?** Publish progressively: thumbnail and lowest rendition first, chunk-parallel transcoding, then higher renditions; show processing state honestly.
**Q2: Storage cost of derivatives is exploding. Levers?** Per-title ladders, delete unwatched high renditions (regenerate on demand), tier cold derivatives, cap ladder by source resolution.
**Q3: A worker dies mid-transcode. Recovery?** Jobs are idempotent and chunk-scoped; queue redelivers, completed chunks are reused via deterministic output keys.
**Q4: Images: pre-generate or transform on the fly?** On-the-fly at CDN for flexibility with cache; pre-generate for predictable sizes and to keep first-hit latency low on hot assets.

## Deep dive — derivations, edge cases and decision rules

### Ladder economics and encoding complexity

A rendition ladder is a rate-distortion allocation problem: each rung spends bitrate $R_i$ to buy quality, and the ladder should place rungs where marginal quality per bit is equal across rungs for the expected viewer bandwidth distribution. Per-title encoding estimates the convex hull of rate-quality points for a specific source — a talking-head video reaches acceptable 1080p quality near 2 Mbps, while fast-motion sport may need 8 Mbps — and picks rungs on that hull, which is where the 20–40% savings come from.

$$\text{storage per title} = \frac{T}{8} \sum_i R_i, \qquad \rho = \frac{\lambda}{c\mu} < 0.8$$

Storage per title is $\frac{T}{8}\sum_i R_i$ for duration $T$, so every rung added for a rarely used bandwidth band costs storage on every title forever; rungs should exist only where viewer population justifies them. Encoding compute scales roughly with pixels times frames times codec complexity: H.264 to HEVC to AV1 each multiply encode cost several-fold for 30–50% bitrate saving, so codec choice is a break-even between one-time encode cost and per-view delivery saving, $N_{\text{views}} \times \Delta R \times T \times p_{\text{egress}} > \Delta C_{\text{encode}}$.

Chunk-parallel transcoding changes wall time, not total work: splitting into $n$ GOP-aligned chunks across $n$ workers gives near-linear speedup until stitching, probing, and the slowest chunk dominate. Queueing theory governs the fleet: with arrival rate $\lambda$ jobs/sec and mean service time $1/\mu$ per worker, utilisation $\rho = \lambda/(c\mu)$ must stay below about 0.8 or queue delay explodes, and priority lanes are really a decision about whose $\rho$ gets protected during overload.

### Second worked example (hypothetical)

Hypothetical: an education platform ingests 2,000 lectures/day averaging 45 minutes, mostly slides with a talking head, viewed on average 30 times each. A fixed ladder summing to 8.5 Mbps stores $\frac{2700}{8} \times 8.5 \approx 2.9$ GB per lecture, about 5.7 TB/day of derivatives. Per-title analysis shows slide content needs far less: a ladder summing to 3.2 Mbps reaches the same measured quality, storing about 1.1 GB per lecture and saving roughly 3.6 TB/day, over 1.3 PB/year before tiering. Delivery saving compounds: 30 views averaging half the lecture at an average selected bitrate saving of 1.5 Mbps saves about $30 \times 1350 \times 1.5 / 8 \approx 7.6$ GB egress per lecture. Sensitivity: if average views were 2 instead of 30, delivery saving shrinks fifteen-fold and expensive AV1 encoding stops paying; transcoding only the top rungs on first view, or keeping H.264, wins for the long tail. Compute: at a hypothetical 0.5× realtime per worker for the full ladder, each lecture needs about 90 worker-minutes, so 2,000 lectures need 180,000 worker-minutes daily — 125 workers continuously, autoscaled on queue depth with a separate fast lane that produces a 360p watchable version within 2 minutes while the full ladder completes behind it.

### Edge cases and failure analysis

Malformed inputs are an attack surface: decoder vulnerabilities and decompression bombs mean workers must be sandboxed with CPU, memory, and duration caps, and poison files dead-lettered after bounded retries rather than crash-looping the fleet. Metadata edge cases — rotation flags, variable frame rate, HDR tone mapping, multi-audio tracks, embedded subtitles — cause the visible defects users report, so probing and normalisation deserve as much engineering as encoding itself. Publishing races matter: marking an asset ready before playlists reference only existing segments produces player errors that look like CDN failures. Derivative invalidation on re-upload or policy change needs versioned keys, or caches serve stale renditions against new metadata. Moderation and fingerprinting in the pipeline create a ordering dilemma — publish fast versus review first — usually resolved by publishing to a limited audience until checks pass.

### Decision rules

Build ladders per title or per content class, and add a rung only where viewer bandwidth data shows population. Choose codec by the views break-even: AV1 for high-view catalogues, H.264 for long-tail or fast-turnaround content. Publish progressively — thumbnail and lowest rung first — and track time-to-first-rendition as the headline SLO. Keep worker utilisation under about 0.8 with priority lanes protecting interactive uploads. Treat derivatives as regenerable: tier or delete cold renditions, keep originals immutable, and version every derivative key.

### Sources

- [FFmpeg documentation](https://ffmpeg.org/documentation.html)
- [RFC 8216: HTTP Live Streaming](https://datatracker.ietf.org/doc/html/rfc8216)

## Cheat sheet
- Original immutable; derivatives regenerable and disposable.
- Async queue + workers; publish renditions progressively, lowest first.
- Chunk-parallel transcoding cuts wall time from hours to minutes.
- Ladder storage ≈ sum of bitrates × duration / 8; per-title encoding saves 20–40%.
- Idempotent jobs keyed by asset+rendition+version; DLQ for poison files.
- Moderation/fingerprinting runs before publication.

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

## Cheat sheet
- Original immutable; derivatives regenerable and disposable.
- Async queue + workers; publish renditions progressively, lowest first.
- Chunk-parallel transcoding cuts wall time from hours to minutes.
- Ladder storage ≈ sum of bitrates × duration / 8; per-title encoding saves 20–40%.
- Idempotent jobs keyed by asset+rendition+version; DLQ for poison files.
- Moderation/fingerprinting runs before publication.

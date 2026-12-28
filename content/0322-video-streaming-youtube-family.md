---
title: Video streaming / YouTube family
group: 16 · Case playbooks & pattern recognition
order: 322
---
# Video streaming / YouTube family

## Prompt, objective, constraints
Design a video streaming platform (YouTube family): upload, transcode, store, and stream video adaptively to global viewers, with search/recommendations adjacent. Objective: media pipeline, CDN economics, adaptive bitrate (ABR) playback, and metadata systems. Constraints: uploads are large and resumable; viewing egress dwarfs everything else; playback start latency and rebuffering define quality; popular content is extremely skewed.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| upload + transcode |     | chunked object     |     | CDN edge cache     |
|                    | --> | store              | --> |                    |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- ABR player feedback ----+
```

## Clarifying questions
Upload volume and max size/duration? Live streaming in scope? Viewer scale, watch hours, geographic spread? Latency target (VOD vs low-latency live)? DRM/geo-restrictions? Recommendation/search depth expected? Cost sensitivity and codec support (AV1 licensing/device coverage)?

## Structure
Upload path: resumable chunked upload to object storage → ingest queue → transcoding farm (parallel per-chunk encoding) → rendition ladder + thumbnails/sprites → metadata DB → CDN publication. Playback: manifest (HLS/DASH) → CDN edge segments → ABR player switching renditions by measured throughput. Supporting: view counting, comments, search index, recommendation candidates, copyright fingerprinting, analytics pipeline.

## Quantified model solution
Hypothetical: 500 hours uploaded/minute is the famous real-world scale; use a smaller hypothetical: 10k hours/day uploaded, average 10 min at source. Transcode ladder: 144p-2160p, say 6 renditions; total encoded size ≈ 3-5× a single 720p copy. A 10-minute video at 720p (~2.5 Mbps) ≈ 187 MB; full ladder ≈ 600 MB. Daily new storage: 60k videos × 600 MB ≈ 36 TB/day before replication — object storage with lifecycle tiering for cold renditions (delete rarely watched high renditions, re-encode on demand).

Viewing: 100M views/day, average 8 min at ~2 Mbps average delivered ≈ 120 MB/view → 12 PB/day egress. At CDN $0.02/GB, ≈ $240k/day; egress is the business. Levers: cache hit ratio (popular content served from edge; long tail from origin shield), per-title/per-scene encoding ladders (save 20-40% bytes), AV1 where device support allows (~30% saving vs VP9/H.264 class), starting rendition choice to balance startup vs quality. Transcoding: chunk video into ~10 s GOP-aligned segments, encode chunks in parallel across a fleet (spot capacity), assemble manifests; a 10-min video becomes playable at low rendition within a minute, full ladder follows. View counts: async aggregation, approximate real-time, exact in batch.

Creator tooling is half the platform: upload analytics, copyright claims management, monetisation eligibility, and comment moderation queues all read from the same event pipelines as viewer analytics, with stricter accuracy requirements where money is involved. Recommendation and search sit downstream of the media core, consuming watch events; the interview should keep them as adjacent systems with defined interfaces rather than designing them fully. Thumbnail/title experimentation, chapters, captions (ASR pipeline with language detection), and accessibility features are post-processing jobs in the ingest DAG. Rights management — geo-blocking, DRM for premium content, takedown with CDN purge — must be enforced at manifest and segment delivery, not merely hidden in the UI.

## Comparisons & trade-offs
| Choice | Wins when | Loses when |
|---|---|---|
| HLS/DASH segmented ABR | adaptive quality, CDN-friendly | segment latency for live |
| Progressive download | simplicity, small scale | no adaptation, wasted bytes |
| Full ladder upfront | instant quality choice | encode/storage cost for unwatched video |
| Lazy/on-demand renditions | long-tail economics | first-viewer latency/quality |
| AV1/VP9 | 30%+ byte savings at scale | encode cost, device support |
| Own CDN vs third-party | control, unit cost at huge scale | capex, operations |
| Chunk-parallel transcode | fast time-to-playable | pipeline complexity |

## Scaling and cloud mapping
Origin in object storage with CDN shield; metadata sharded by video ID; upload sessions resumable via multipart APIs. AWS: S3 multipart, MediaConvert or EC2 spot fleet, CloudFront, DynamoDB metadata, Kinesis analytics. GCP: Cloud Storage, Transcoder API/GKE spot, Cloud CDN, Bigtable/Spanner metadata. Azure: Blob storage, Media Services/AKS, Front Door CDN, Cosmos DB. Multi-region: replicate popular content proactively, pull-through cache the tail; uploads land in nearest region, metadata replicated asynchronously.

## Failure modes & traps
Transcoding queue backlog during viral upload events delaying time-to-playable — prioritise first rendition and popular creators. Egress bill shock from a viral video with poor cacheability (unique URLs, signed-URL fragmentation). Player ABR oscillation causing quality flapping. Copyright/geo enforcement applied after CDN caching — purge and token checks at edge. Counting views synchronously on playback path. Storing every rendition forever for unwatched uploads.

## Interview follow-ups
**Q: Live streaming added?** A: Ingest RTMP/SRT, real-time transcoding, short segments or LL-HLS/WebRTC for latency, DVR window in object storage; cost model changes completely.
**Q: Viral video, origin melting?** A: CDN request coalescing, origin shield, pre-warming edges, signed URL design that preserves cache keys.
**Q: Reduce egress cost 30%?** A: Per-title ladders, AV1 for hot titles, better ABR startup, cache hit ratio, negotiated CDN rates — in measured order.
**Q: Upload from poor networks?** A: Resumable chunked upload with per-chunk checksums, parallel chunks, pause/resume across sessions.
**Q: View count accuracy vs latency?** A: Approximate streaming counters for display, exact batch reconciliation for payouts.

## Rubric & closing
Strong answers quantify egress dominance, chunk-parallel transcoding, ladder economics, and CDN behaviour under skew. Closing: "Uploads land resumably in object storage and are transcoded in parallel chunks into an adaptive ladder, published behind a CDN. Playback is manifest-driven ABR from edge caches, metadata and counts are asynchronous, and cold renditions tier or regenerate on demand. The design's centre of gravity is egress cost, managed through cache hit ratio, per-title encoding, and modern codecs where devices allow."

## Deep dive — derivations, edge cases and decision rules

Live streaming changes the cache equation because every viewer wants the same few newest segments. For segment duration $d$, rendition bitrate $b$, and $V$ concurrent viewers, delivered bandwidth is approximately $Vb$, while origin fill for one rendition is only one segment every $d$ seconds if edges coalesce requests. Cache efficiency therefore depends on segment popularity and request synchrony:

$$\text{origin requests per segment}\approx E\left[1-(1-p)^V\right]$$

for $E$ edge locations each seeing a viewer with probability $p$. Once $V$ is large, nearly every edge needs each segment once, but that is still tiny beside viewer traffic. Shorter segments reduce live latency yet increase manifest updates, request overhead, encoding inefficiency, and the chance that a viewer requests a segment before all edges have it. The optimum is a latency-versus-overhead choice, not "shortest possible".

Consider a live football final with $3$ million concurrent viewers and an average delivered bitrate of $4.5$ Mbps after adaptive switching. Egress is $13.5$ Tbps, or about $6.1$ PB over a $100$-minute match. At a hypothetical blended CDN price of USD $0.012$ per GB, delivery costs roughly USD $73{,}000$ for the event. If better per-title encoding and a leaner ladder reduce average bitrate by $18\%$ without raising rebuffering, the saving is about USD $13{,}000$ per match. Sensitivity is dominated by concurrency and bitrate, not storage: a $20\%$ audience surge adds about USD $14{,}600$, whereas halving segment duration from $6$ to $3$ seconds might add only a few percent in request and encoding overhead while cutting glass-to-glass latency materially. Conversely, forcing a premium $12$ Mbps rendition to capable televisions could raise egress far more than any origin optimisation can recover.

Edge cases appear at kickoff and after goals, when millions join or seek simultaneously and request the same manifest. Signed URLs with per-user query strings can fragment cache keys and destroy hit ratio. A rendition ladder missing an intermediate bitrate causes oscillation between blurry and buffering. DRM licence failure can look like a CDN outage, while regional blackout rules must apply before segment delivery, not merely hide the play button. Live captions, alternate audio, and accessibility tracks multiply segment variants. If the encoder falls behind, players drain buffers together and then hammer the edge for the next segment in synchrony, creating a self-made thundering herd.

Decide from measured player outcomes. If rebuffering rises while average bitrate also rises, then cap the top rendition or add an intermediate rung rather than buying more egress. If live latency matters for betting or interaction, then use shorter segments and accept overhead; if it does not, prefer longer segments and cheaper encoding. If cache hit ratio drops during a spike, then inspect cache-key fragmentation and request coalescing before scaling origin. If one device class causes disproportionate licence or decode failures, then serve it a constrained ladder instead of degrading everyone. If a match is regionally restricted, then enforce entitlement at manifest and segment layers with purgeable tokens.

Player telemetry closes the loop between encoding choices and viewer experience. Track startup time, rebuffer ratio, average delivered bitrate, rendition switches per minute, and abandonment, segmented by device, network, and region. A ladder change that saves $18\%$ of bytes but raises rebuffering from $0.4\%$ to $0.9\%$ of watch time may lose more advertising or subscription value than it saves in CDN charges. For the football final, $3$ million viewers watching $100$ minutes produce $300$ million viewer-minutes; an extra $0.5$ percentage point of rebuffering equals $1.5$ million minutes of spinning player. That framing lets product and infrastructure compare unlike quantities honestly. Experiments during live events are risky because audiences and network conditions differ by match, so use shadow encoding, historical replay, and gradual rollout by region. Keep a rollback ladder ready, and ensure manifests can switch without forcing every player to restart.

### Sources
- [RFC 8216 HLS](https://www.rfc-editor.org/rfc/rfc8216)
- [Apple HTTP Live Streaming](https://developer.apple.com/documentation/http-live-streaming)

## Cheat sheet
- Egress dominates: views × minutes × bitrate; price it first.
- Chunked resumable upload; chunk-parallel transcode; playable low rendition first.
- ABR ladder 144p-2160p; per-title ladders save 20-40% bytes.
- CDN hit ratio and cache-key hygiene protect the origin and the bill.
- Lazy renditions + tiering for the long tail; AV1 for hot content.

## Primary sources


- AWS Documentation, Choosing an AWS compute service (EC2, Lambda, ECS/EKS, Fargate, Batch): https://docs.aws.amazon.com/decision-guides/latest/decision-guides/choosing-aws-compute-service.html?tag=sekin0c-20
- Google Cloud Documentation, Select a managed container runtime environment (Cloud Run incl. functions, GKE Autopilot): https://cloud.google.com/architecture/select-managed-container-runtime-environment
- Microsoft Learn, Comparing AKS with other Azure container options (AKS Automatic, Container Apps, Functions): https://learn.microsoft.com/en-us/azure/aks/compare-container-options-with-aks
- Google Cloud Documentation, Gemini Enterprise Agent Platform name changes (Vertex AI -> Agent Platform, Agent Engine -> Agent Runtime, Vertex AI Search -> Agent Search, Vector Search 2.0 -> Agent Retrieval): https://cloud.google.com/gemini-enterprise-agent-platform/vertex-ai-name-changes
- Microsoft Learn, What is Foundry IQ? (Azure AI Search is now Foundry IQ; agentic retrieval): https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/what-is-foundry-iq

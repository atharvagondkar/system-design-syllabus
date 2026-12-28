---
title: URL shortener / pastebin family
group: 16 · Case playbooks & pattern recognition
order: 319
---
# URL shortener / pastebin family

## Prompt, objective, constraints
Design a URL shortener (and its pastebin sibling): create a short code for a long URL or text paste, redirect visitors fast, support custom aliases, expiry, and click analytics. Objective: demonstrate key generation, read-heavy scaling, caching, and abuse control. Constraints to assume and state: redirects are latency-critical (p99 under 100 ms), creation is comparatively rare, codes must not collide or be guessable for private pastes, and analytics must not slow the redirect path.

## Clarifying questions
Read:write ratio and scale (links/day, redirects/day)? Custom aliases and their uniqueness rules? Expiry/retention and deletion? Analytics granularity (per-click events or aggregates, real-time or hourly)? Private/unlisted pastes needing unguessable codes? Geographic distribution and availability target for redirects? Abuse policy: spam/malware link scanning, rate limits, takedown process?

## Structure
API: POST /links {url, alias?, ttl?} → code; GET /{code} → 301/302 redirect; GET /links/{code}/stats. Components: stateless API tier, key-generation service or counter-based allocation, primary store mapping code → URL/metadata, cache for hot codes, async click pipeline (queue → stream aggregation → analytics store), CDN/edge caching for popular redirects where semantics allow.

## Diagram

```
[POST /links] --> [Code generator: base62] --> [Store: code -> URL]
[GET /{code}] --> [Cache] --> [302 redirect]   analytics async via queue
```

## Quantified model solution
Hypothetical scale: 10M new links/day, 1B redirects/day. Redirects ≈ 11,600 QPS average, ~35k peak; writes ≈ 116 QPS average. Read:write ≈ 100:1 — a caching and read-replica problem, not a write problem. Storage: 10M × 500 B (code, URL, metadata, indexes) = 5 GB/day, ~1.8 TB/year before replication; trivially shardable, and even a single well-indexed store with replicas survives early scale.

Code generation: base62 alphabet; 7 characters give 62^7 ≈ 3.5 trillion codes. Options: (a) distributed counter (range allocation to app servers, encode counter in base62) — no collisions, but sequential codes are enumerable; mitigate by permuting/obfuscating or using longer random codes for private items. (b) Random codes with uniqueness check — collision probability by birthday bound: at 1B codes in 3.5T space, collisions on insert are rare and retry is cheap. (c) Hash of URL truncated — dedupes identical URLs but leaks equality and complicates custom aliases/expiry. Default answer: counter ranges for public short links, random 10-12 char codes for unlisted pastes.

Redirect path: cache-aside in Redis; with Zipf skew, top 1% of codes take most traffic, so hit ratio above 90% is realistic, dropping store reads to ~3.5k QPS peak. 302 (temporary) preserves analytics and editability; 301 caches in browsers and undercounts clicks — choose 302 unless SEO/permanence demands 301. Click events go to a queue (Kafka/Kinesis/Pub/Sub) and aggregate asynchronously; the redirect never waits on analytics. Pastebin variant: content in object storage, metadata in DB, size limits, syntax highlighting client-side, burn-after-reading via atomic delete-on-read flag.

## Comparisons & trade-offs
| Choice | Wins when | Loses when |
|---|---|---|
| Counter + base62 | no collision checks, compact codes | enumeration concern, counter coordination |
| Random codes + retry | unguessable, stateless creation | rare insert retries, longer codes |
| Hash of URL | natural dedupe | alias/expiry semantics, privacy leak |
| SQL primary + replicas | simplicity, constraints, moderate scale | extreme write scale (not this case) |
| KV store (DynamoDB/Cassandra) | massive scale, multi-region | ad-hoc queries, analytics joins |
| Edge/CDN redirects | global latency, origin offload | per-click analytics, instant takedown |

## Scaling and cloud mapping
Scale reads with cache + replicas + CDN; shard by code hash only when storage or write QPS demands. Hot-code protection: replicate hot keys, local in-process cache for the top codes, request coalescing. AWS: ALB + ECS/Lambda API, DynamoDB or Aurora, ElastiCache, Kinesis, CloudFront. GCP: Cloud Run, Firestore/Cloud SQL, Memorystore, Pub/Sub, Cloud CDN. Azure: Container Apps, Cosmos DB/Azure SQL, Azure Cache for Redis, Event Hubs, Front Door. Multi-region: active-active reads with eventual replication of new links (a link created in one region may 404 briefly elsewhere — mitigate by read-through to origin region on miss).

## Failure modes & traps
Enumerable sequential codes exposing private pastes. Analytics write on the redirect path coupling availability. Cache stampede when a viral code expires. Open-redirect abuse and malware links without scanning/takedown. 301 caching making deleted links immortal in browsers. Counter service as single point of failure — allocate ranges in blocks so servers work through partitions. Forgetting expiry cleanup and alias squatting/abuse rules.

## Interview follow-ups
**Q: Two users pick the same custom alias?** A: Unique constraint/CAS on alias; first writer wins, loser gets a clear error and suggestions.
**Q: Redirect latency globally?** A: CDN/edge cache for hot codes, regional read replicas, anycast; measure p99 by region.
**Q: Exact click counts in real time?** A: Stream aggregation with approximate counters; exactness costs latency — offer near-real-time aggregates plus raw event export.
**Q: Link must be deleted instantly everywhere?** A: Tombstone in store, cache invalidation broadcast, short CDN TTLs; accept seconds-level propagation and say so.
**Q: 100× writes?** A: Shard by code, stateless random generation, async metadata enrichment; reads still cache-dominated.

## Rubric & closing
Strong answers quantify the 100:1 read skew, justify code generation with collision maths, keep analytics off the redirect path, and handle abuse/expiry. Closing (60-90s): "Creation allocates a base62 code from pre-allocated counter ranges, stored with metadata; redirects are cache-first with 302s, falling through to sharded storage on miss; clicks stream asynchronously into aggregates. The design scales reads via cache, CDN, and replicas, and the main risks — enumeration, hot keys, abusive links — are handled with random codes for private items, hot-key replication, and scanning plus takedown."

## Deep dive — derivations, edge cases and decision rules

Hot-link capacity is governed less by total redirects than by concentration on one code. If a code receives share $s$ of $R$ requests per second and a cache tier serves each key from $k$ replicas, the hottest replica sees roughly $sR/k$ before local caching. Queueing delay rises nonlinearly as utilisation $\rho$ approaches one; a simple $M/M/1$ intuition gives mean waiting proportional to

$$W\propto\frac{\rho}{1-\rho}$$

so moving from $\rho=0.8$ to $\rho=0.95$ multiplies the queueing factor from $4$ to $19$. This is why a viral code needs key replication, request coalescing, or edge caching even when fleet-average utilisation looks comfortable. Creation capacity follows a different constraint: code-space occupancy. With alphabet size $a$, length $L$, and $n$ issued codes, random-insert collision probability per attempt is near $n/a^L$, so retry cost stays negligible until occupancy becomes a visible fraction of the space.

Use a stadium QR-code scenario rather than steady web traffic. A printed code on $60{,}000$ seats is scanned by $35\%$ of attendees within four minutes, producing $21{,}000$ redirects, averaging $88$ per second but peaking near $400$ per second as a goal replay prompts simultaneous scans. That is trivial globally, yet if all requests hash to one cache shard also serving a sponsor link at $3{,}000$ requests per second, the combined key can saturate a single-threaded shard. Replicating the hot mapping to $16$ edge locations and allowing a $30$-second CDN TTL cuts origin lookups to at most about two per location per minute, while click counting becomes approximate. Sensitivity flips if the destination must change instantly for safety: shortening TTL to $2$ seconds raises origin refreshes fifteen-fold but still leaves only about $480$ lookups per minute across locations. The expensive requirement is exact, immediate per-scan attribution, because it forces every scan through a counting path; sampled or batched counters remove that coupling.

Edge cases include scanners prefetching links, security tools detonating URLs, and users photographing a code for later use after expiry. A destination that redirects again can create loops or open-redirect chains that evade initial malware checks. Custom aliases raise trademark, profanity, and squatting disputes, while deleted destinations may remain in browser or messaging-app previews. Pastebin variants add content-type sniffing: a text paste served as HTML becomes stored cross-site scripting unless content disposition and sniffing protections are explicit. Clock skew can expire links early in one region, and analytics bots can make a private paste appear popular enough to trigger retention or abuse rules.

Decide by concentration and mutability. If one code exceeds roughly $5\%$ of redirect traffic or saturates a shard, then replicate that key and cache at the edge rather than scaling the whole fleet. If takedown must take effect within seconds, then use short TTLs plus active purge and accept approximate click counts. If codes protect private material, then use long random codes and treat rate limiting as secondary. If destination changes are rare but attribution is contractual, then keep $302$ redirects and batch events with durable client-side beacons where possible. If alias demand creates disputes, then reserve namespaces and publish a reclaim policy before opening custom names.

Analytics design should state its error bounds as plainly as redirect latency. If click events are batched every $30$ seconds from $200$ edge locations, a dashboard can lag by batch interval plus stream processing, while a lost batch undercounts by the scans in that window. For the stadium code, $21{,}000$ scans with $1\%$ event loss means about $210$ missing clicks, immaterial for crowd operations but material if a sponsor pays per scan. Sampling changes the maths: counting one scan in ten and multiplying by ten gives an estimate whose relative standard error near $\sqrt{(1-p)/(np)}$ is about $2\%$ for $21{,}000$ scans at $p=0.1$. Deduplication is harder than counting because the same phone may scan twice, a scanner may prefetch, and a photograph may be scanned days later. Define a click as a redirect served, a unique device, or a landing-page beacon, and do not silently switch definitions between reports. That definition drives storage, privacy retention, and dispute handling.

### Sources
- [RFC 3986 URI](https://www.rfc-editor.org/rfc/rfc3986)
- [DynamoDB developer guide](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/Introduction.html)

## Cheat sheet
- 62^7 ≈ 3.5T codes; counter ranges avoid collisions, random codes avoid enumeration.
- Read:write ~100:1; cache hit ratio >90% under Zipf skew.
- 302 for analytics/editability; 301 only for permanence.
- Analytics async via queue; never block redirects.
- Pastebin: object storage for content, metadata DB, atomic burn-after-read.

---
title: Content delivery for user-generated media
group: 8 · Storage & files
order: 179
---
# Content delivery for user-generated media

## Definition
Content delivery for user-generated media (UGM) serves photos and videos uploaded by users to viewers worldwide via a CDN: origin storage holds originals/derivatives, edge caches near viewers serve repeat requests, and cache keys, TTLs, signed URLs, and purge mechanisms control freshness and access. The design balances cache hit ratio (cost and latency) against privacy, freshness, and the long tail of rarely viewed content.

## Intuition
A photo viewed by ten friends in one city should not be fetched from a single origin region ten times, and a viral video should not melt the origin when a million viewers arrive in an hour. CDNs turn popularity into an advantage: the first request warms the edge, the rest are served locally. The hard parts are the opposite cases — private media that must not leak through caches, deleted content that must disappear, and the long tail that never repeats.

## Diagram

```
[Viewer] --> [CDN edge cache] --hit--> [Media bytes]
                  | miss
                  v
             [Origin object storage]   (purge + signed URLs for private)
```

## How it works / Formal theory
Request flow: viewer → nearest edge PoP → cache hit serves immediately; miss fetches from origin (often via an origin shield, a mid-tier cache that collapses many edge misses into one origin fetch), stores, and serves. Cache key design decides hit ratio: include the media ID and rendition, exclude irrelevant query parameters, normalise signed-URL parameters so different signatures for the same object still hit one cache entry (or use signed cookies). TTLs are long for immutable media (content-addressed or versioned URLs: `Cache-Control: public, max-age=31536000, immutable`), short or private for sensitive content. Private media uses signed URLs with short expiry and `Cache-Control: private` or CDN token auth that still allows shared caching with authorisation checked at edge. Deletion/privacy takedowns need purge APIs plus short TTLs as backstop; purge propagation is minutes, not instant, which matters for legal removals.

```
hit ratio h: origin egress = (1-h) x viewer egress
cost ≈ edge_egress_price x total + origin_price x (1-h) x total
latency: hit ~10-30 ms to first byte; miss adds origin RTT + fetch
```

Adaptive bitrate video segments are small immutable objects, ideal for caching; live/low-latency streaming uses shorter segments and partial caching. Image CDNs transform on the fly (resize/format per device) and cache each variant. Hot-object protection: request coalescing/collapsing so a viral miss triggers one origin fetch, not ten thousand.

## Worked example
Hypothetical: a social app serves 500 TB/month of media egress. Direct from origin storage at a hypothetical $0.05/GB: $25,000/month and poor global latency. Via CDN at $0.02/GB edge egress: $10,000, plus origin fetch on misses. At 92% hit ratio, origin egress is 40 TB ≈ $2,000, total ≈ $12,000 — and p50 latency drops from 180 ms to 25 ms. The tail matters: 70% of objects are viewed fewer than 5 times ever, contributing most origin fetches but little egress; long TTLs still help because storage at edge is the CDN's problem. A privacy incident requires purging one video: purge API invalidates edges within minutes, origin object is deleted and its URL versioned, and signed URLs for it expire within 5 minutes, bounding residual exposure.

## Comparisons & trade-offs

| Approach | Latency | Cost | Privacy/freshness | Fits |
|---|---|---|---|---|
| Origin only | High globally | Egress-expensive | Full control | Tiny scale, private |
| CDN, long TTL, versioned URLs | Lowest | Best hit ratio | Purge needed for deletes | Public media |
| CDN + signed URLs/cookies | Low | Good if cache key normalised | Authorised access, short expiry | Private/friends-only |
| No-store/private cache | Origin-like | Highest | Strongest | Highly sensitive media |
| P2P-assisted delivery | Variable | Lowest egress | Hard control | Massive live events |

## Failure modes & traps
- Signed URLs in cache keys fragmenting the cache: every viewer misses.
- Deleted or made-private media still served from edge caches because purge/TTL was not designed.
- Thundering herd on a viral object's cache miss overwhelming origin without request coalescing or origin shield.
- Cache key ignoring rendition/format, serving desktop images to mobile or wrong video quality.
- Hot-linking and scraping draining egress; signed URLs, referer checks, and rate limits mitigate.
- Long TTLs on mutable URLs (profile photo at fixed URL) serving stale images for days.

## Interview follow-ups
**Q1: How do you serve private photos through a CDN safely?** Signed URLs/cookies with short expiry, cache key excluding signature, edge authorisation, purge on privacy change.
**Q2: Hit ratio is 60% and origin costs hurt. Levers?** Fix cache keys, longer TTLs with versioned URLs, origin shield, pre-warming predicted-popular content, larger cache footprint tier.
**Q3: A video goes viral; origin is melting. Immediate steps?** Request coalescing, origin shield, raise TTL, serve stale while revalidating, scale origin read capacity.
**Q4: User deletes a photo; copies exist at edges. Guarantees?** Purge API + short signed-URL expiry + origin deletion; be honest that purge is minutes, and design TTLs accordingly for sensitive content.

## Deep dive — derivations, edge cases and decision rules

CDN economics follow from the popularity distribution of user-generated media, which is heavily skewed: request counts per object roughly follow a Zipf-like law, so a small head of objects generates most egress while a vast tail is viewed a handful of times. If the edge cache holds the top fraction of objects covering a hit ratio $h$ of requests, origin egress is $(1-h)$ of total, and total cost is

$$C = E \cdot p_{edge} + (1-h) E \cdot p_{origin}$$

for total egress $E$. Because $p_{origin}$ is typically two to three times $p_{edge}$, raising $h$ from 0.80 to 0.95 cuts the origin term by a factor of four, often worth more than negotiating edge prices. The tail imposes the opposite pressure: caching a tail object costs edge storage and a fill fetch, and if it is never re-requested from that PoP, the fill was pure overhead — but since edge storage is the CDN's cost, the customer's real tail cost is origin fetches on first views, which no cache policy can avoid. Request coalescing changes the viral case: without it, $N$ simultaneous misses for one object produce $N$ origin fetches; with coalescing plus an origin shield, they produce one fetch per shield region. Cache-key hygiene is a multiplier on $h$: if a tracking parameter with $k$ distinct values enters the key, one object fragments into $k$ entries and effective hit ratio for that object falls toward $1/k$ of its potential.

Hypothetical second example: a short-video app serves 2.4 PB/month. Edge egress is a hypothetical \$0.015/GB and origin egress \$0.05/GB. At $h = 0.88$, cost is $2.4\mathrm{M\ GB} \times 0.015 + 0.12 \times 2.4\mathrm{M} \times 0.05 = \$36{,}000 + \$14{,}400 = \$50{,}400$ per month. Fixing cache keys (stripping per-user signed parameters) and adding an origin shield lifts $h$ to 0.96: origin term falls to \$4,800 and total to \$40,800, saving about \$115,000 a year for a configuration change. Sensitivity: a viral event tripling egress for one weekend barely moves monthly cost if the viral objects are cacheable, since the extra egress is almost all edge-priced; the same event on private, uncacheable media triples the origin term and can saturate origin bandwidth, which is why private-media architecture, not public virality, sizes the origin. If signed-URL expiry is shortened from 24 hours to 5 minutes for privacy, hit ratio is unaffected provided signatures are excluded from the cache key and authorisation is checked at the edge — a key design detail with six-figure consequences.

Edge cases centre on correctness under change. A profile photo at a fixed URL with a one-year TTL will serve the old photo long after update unless the URL is versioned or purged; versioned URLs are the robust answer, purge the reactive one. Purge itself is eventually consistent across PoPs, so a legal takedown needs origin deletion plus purge plus short signed-URL expiry as layered bounds on exposure, and the honest guarantee to communicate is minutes, not instant. Range requests for video seeking can fragment cache entries if the CDN caches per-range; modern CDNs coalesce ranges, but origin must support range GETs or every seek becomes a full-object fetch. Hot-linking and credential sharing show up as egress with no corresponding product engagement; referer checks are weak, signed URLs with per-user rate limits are the enforceable control.

Decision rules: version every media URL and set TTL to a year with `immutable` for public content. Exclude signatures and tracking parameters from cache keys, always. Enable origin shield and request coalescing before any expected viral moment, not after. Alert when hit ratio drops more than 3 points week over week, since that signals a key or TTL regression. Size origin bandwidth for the private/uncacheable fraction plus a full-cache-cold restart, not for average misses. Keep signed-URL expiry at or under 1 hour for private media, 5 minutes for sensitive content.

### Sources
- [Amazon CloudFront developer guide](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/Introduction.html)
- [HTTP caching, RFC 9111](https://datatracker.ietf.org/doc/html/rfc9111)## Cheat sheet
- Versioned immutable URLs + long TTL = high hit ratio.
- Normalise cache keys; exclude signatures and tracking params.
- Origin shield + request coalescing stop thundering herds.
- Private media: signed URLs/cookies, edge auth, purge on change.
- Origin egress = (1 − hit ratio) × total egress; hit ratio is money.
- Deletion needs purge plus expiry backstops; purge is minutes, not instant.

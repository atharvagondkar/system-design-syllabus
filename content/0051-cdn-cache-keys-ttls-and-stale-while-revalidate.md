---
title: CDN cache keys, TTLs and stale-while-revalidate
group: 3 · Load balancing & traffic
order: 51
---

# CDN cache keys, TTLs and stale-while-revalidate

## Definition

A CDN cache key is the normalised identity under which a response is stored and looked up — typically scheme, host, path, and selected query parameters and headers. Two requests with the same key share a cached response; differing keys are different objects. TTLs (Cache-Control max-age/s-maxage) bound how long a stored response is fresh, and stale-while-revalidate (SWR) permits serving a stale response for a defined window while asynchronously refreshing it, trading bounded staleness for latency and origin protection.

## Intuition

The cache key is the label on a warehouse shelf. Too coarse a label and customers receive each other's parcels; too fine and every parcel gets its own shelf, so nothing is ever found twice. Most CDN incidents and most disappointing hit ratios are labelling problems: a tracking parameter in every URL fragmenting the cache, or a cookie that should have partitioned responses being ignored. TTL and SWR then decide how long the shelf contents can be trusted before someone checks the warehouse again.

## Diagram

```text
Request URL + headers/cookies --> cache key (normalised?)
   key hit + fresh        -> serve from edge
   key hit + stale (SWR)  -> serve stale, revalidate in background
   key miss / purge       -> fetch origin, store with TTL
Wrong key (cookie in key, or missing) = no hits, or leaked data.
```

## How it works / Formal theory

Key design starts from variance: include exactly the inputs that change the response. Query strings are the classic trap — utm_* marketing parameters, click IDs, and cache-busting tokens make every URL unique and destroy hit ratio, so CDNs allow query-parameter allowlists or sorting/normalisation. Headers named in Vary (Accept-Encoding, Accept-Language, sometimes User-Agent classes) multiply variants; each variant is a separate cached object with its own hit ratio, so varying on full User-Agent can fragment a popular object into thousands of cold copies. Cookies usually bypass cache entirely unless the CDN is configured to strip or selectively include them; getting this wrong in one direction kills hit ratio, in the other leaks personalised content.

Freshness controls layer: browser TTL (max-age) versus shared-cache TTL (s-maxage), stale-while-revalidate=60 meaning serve stale up to 60 s past expiry while one background revalidation runs, and stale-if-error=86400 meaning serve stale for a day if origin errors. SWR converts expiry from a latency cliff (first request after TTL pays full origin latency, and under load many do) into a background refresh, and combined with request collapsing means origin sees roughly one revalidation per object per TTL window per shield. Effective staleness is TTL + SWR window in the worst case, which must fit the product's freshness budget — a price page might allow 30 s, a news homepage 60 s, an account balance zero.

Capacity effect: hit ratio is multiplicative with key hygiene. A hypothetical object requested 10,000 times/s with a 60 s TTL should generate about one origin fetch per minute per shield; if a random query parameter fragments it into unique keys, origin sees 10,000 requests/s for that object — a 600,000× difference from a one-line config error. Negative caching (caching 404s briefly) and caching redirects belong in the same conversation, as does respecting origin Cache-Control: private/no-store, which CDNs must never override for authenticated responses.

```text
origin_fetches_per_object ≈ shields / TTL   (with collapsing + SWR)
worst_case_staleness = TTL + stale_while_revalidate_window
variants = product of Vary dimensions (each fragments hit ratio)
```

```text
Request ─▶ normalise key (host+path+allowlisted query+Vary headers) ─▶ hit? serve
                                                              └ stale? serve + async revalidate
```

## Worked example

Hypothetical: a product page gets 50,000 requests/s at peak. Initially every URL carries a unique click ID, edge hit ratio is 12%, and origin absorbs 44,000 requests/s, requiring a large fleet and still timing out. The team allowlists only the product-id and language parameters in the cache key, strips cookies for anonymous traffic, sets s-maxage=30 with stale-while-revalidate=120 and stale-if-error=3600. Hit ratio rises to 98.5%; origin sees about 750 requests/s, mostly revalidations. Worst-case price staleness is 150 s, which the business accepts for catalogue pages but not checkout, where prices are revalidated synchronously. During a later origin outage, stale-if-error keeps catalogue pages serving for an hour while checkout degrades gracefully — the freshness budget, not hope, decided that behaviour.

## Comparisons & trade-offs

| Control | Effect | Set by | Watch out |
|---|---|---|---|
| Cache key allowlist | Collapses URL variants | CDN config | Dropping a parameter that changes content |
| Vary headers | Per-variant objects | Origin response | Fragmentation from high-cardinality headers |
| s-maxage | Shared-cache freshness | Origin Cache-Control | Overrides max-age for CDNs only |
| stale-while-revalidate | Serve stale, refresh async | Origin/CDN | Worst staleness = TTL + SWR |
| stale-if-error | Serve stale on origin failure | Origin/CDN | Masking a long origin outage |
| Purge by tag | Immediate eviction | API call | Purge storms re-cold the cache |

## Failure modes & traps

- Including all query parameters in the key by default, letting marketing tags fragment the cache into uselessness.
- Varying on User-Agent or cookies with high cardinality, multiplying variants until every copy is cold.
- Ignoring a cookie that personalises content, serving one user's page to everyone — test with two accounts before launch.
- Setting SWR windows without adding them to the staleness budget the product actually promised.
- Caching error responses with long TTLs, so a brief origin bug is served from edge for hours; cache 5xx briefly or not at all, 404s briefly.

## Interview follow-ups

**Q: How do you choose TTL and SWR values?**

From the freshness budget backwards: if content may be 2 minutes stale, TTL 30 s + SWR 90 s fits and keeps origin revalidations low. Tighter budgets need shorter TTLs, purging on change, or no caching.

**Q: Why is hit ratio low despite long TTLs?**

Usually key fragmentation — unique query parameters, cookies bypassing cache, or Vary on high-cardinality headers. Inspect top cache keys and miss reasons before touching TTLs.

**Q: What does stale-if-error buy you?**

Availability during origin incidents: edges keep serving the last good copy for a bounded window. Pair it with alerting so a masked outage is still paged.

**Q: How do authenticated pages get CDN benefits?**

Cache the anonymous shell/fragments and fetch private fragments separately, or use short TTLs with per-user keys only where safe. Never share-cache private responses.

**Q: Purge or short TTL for price changes?**

Versioned URLs for assets, tag purge for known changes, short TTL+SWR as the safety net. Purge alone is not a freshness guarantee because propagation takes time.

## Cheat sheet

- Cache key = normalised identity; include exactly what changes the response.
- Allowlist query params; beware Vary/cookie fragmentation and leaks.
- SWR: serve stale + async refresh; worst staleness = TTL + SWR window.
- stale-if-error is an availability feature with a bounded window.
- With collapsing, origin fetches per object ≈ shields/TTL, not user rate.

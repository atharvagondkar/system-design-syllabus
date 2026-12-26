---
title: CDN architecture: PoPs, origin shield, cache hierarchy
group: 3 · Load balancing & traffic
order: 50
---

# CDN architecture: PoPs, origin shield, cache hierarchy

## Definition

A content delivery network is a globally distributed cache tier: points of presence (PoPs) near users serve content from edge caches, fetching misses from regional mid-tier caches or an origin shield, which in turn fetches from the origin servers. The hierarchy exists to maximise cache hit ratio and minimise origin load and user latency simultaneously: edges are numerous and close but small, shields are fewer and larger, and the origin sees only the aggregated miss stream of the whole network rather than per-user demand.

## Intuition

Think of a library system: neighbourhood branches (edge PoPs) hold popular books close to readers, a central warehouse (origin shield) holds everything and restocks branches, and the publisher (origin) only ships to the warehouse. Without the warehouse, every branch ordering the same new book hammers the publisher simultaneously. The shield's job is request collapsing at global scale — turning thousands of edge misses for the same object into one origin fetch.

## Diagram

```text
User --> Edge PoP cache --miss--> Origin shield --miss--> Origin
            | hit: near user        | collapsing: many     | truth
            v                       v edge misses -> 1     v
         response                regional cache        app + DB
Origin load = user rate x (1-edge hit) x (1-shield hit)
```

## How it works / Formal theory

Hit ratio maths drives the design. If edge hit ratio is 90% and shield hit ratio on the remaining misses is 80%, origin sees 2% of user requests: at a hypothetical 1 million requests/s, that is 20,000 origin requests/s instead of 100,000 without a shield. Bandwidth tells the same story: serving 95% of bytes from edge reduces origin egress — often the dominant cost — by 20×. Cacheability is the lever: static assets, images, video segments, and even HTML with short TTLs and stale-while-revalidate can be cached; personalised responses need cache-key design (vary on the right headers, strip cookies) or edge-side includes/fragment caching to separate cacheable shell from private fragments.

PoP placement trades latency against hit ratio: more, smaller PoPs put content closer to users (often single-digit to tens of milliseconds, geography-dependent) but each holds less, so long-tail objects miss more often; fewer, larger PoPs raise hit ratio but add network distance. Tiered caching resolves the tension — small edges for latency, big shields for hit ratio. Anycast or DNS steering sends users to a PoP, and the CDN's private backbone often beats public internet paths between PoP and origin, so even cache misses can be faster via CDN than direct. TLS termination at the edge with session resumption and HTTP/3 further cut connection setup for distant users.

Invalidation and freshness are the operational core: TTLs bound staleness, purge APIs evict specific URLs/tags (tag-based purging, e.g. surrogate keys, is essential at scale), and stale-while-revalidate/stale-if-error keep serving during origin trouble. Origin protection features — request collapsing, rate limiting to origin, and shield-only origin access via signed requests — prevent a cache-miss storm or direct-to-origin attack from bypassing the CDN entirely.

```text
origin_request_rate = user_rate x (1 - edge_hit) x (1 - shield_hit)
origin_egress_saved ≈ byte_hit_ratio (often 90-98% for media)
latency_edge ≈ RTT(user, PoP) vs RTT(user, origin region)
```

```text
User ─▶ Edge PoP (cache) ─miss─▶ Origin shield (regional cache) ─miss─▶ Origin
              ▲ hit: ~5-20 ms              ▲ collapsing: 1 fetch for many edges
```

## Worked example

Hypothetical: a video/image site serves 300,000 requests/s averaging 200 KB, about 480 Gbps of egress. Direct from origin that bandwidth is ruinous and a single region cannot serve global users within latency targets. With edge byte-hit ratio of 96% and a shield catching 75% of edge misses, origin egress falls to roughly 300,000 × 4% × 25% × 200 KB ≈ 4.8 Gbps — a 100× reduction — and origin request rate falls to about 3,000/s, servable by a modest fleet. Users mostly hit a PoP within 10–30 ms instead of a cross-continent origin at 150 ms+. The numbers to watch are hit ratio by object class: if a new personalised URL pattern drops edge hit ratio to 70%, origin load triples overnight without any traffic growth.

## Comparisons & trade-offs

| Tier | Count/scale | Role | Hit-ratio contribution |
|---|---|---|---|
| Edge PoP | Hundreds, near users | Latency, TLS termination, DDoS absorption | First and largest filter |
| Origin shield / mid-tier | Few per region/continent | Request collapsing, origin protection | Catches most edge misses |
| Origin | One/few regions | Source of truth, dynamic compute | Sees only aggregated misses |
| Browser cache | Per user | Repeat-visit latency | Removes requests entirely |

## Failure modes & traps

- Caching personalised responses under a shared key, leaking one user's data to another — the cardinal CDN sin; audit cache keys and cookie handling.
- Origin reachable directly, letting attackers or misconfigured clients bypass CDN protection and caching.
- No shield/collapsing, so a viral object's expiry sends thousands of simultaneous edge misses to the origin.
- Long TTLs with no purge path, so a bad deploy or wrong price stays cached globally for hours.
- Treating hit ratio as one number; per-class breakdowns reveal the URL pattern that is quietly destroying origin capacity.

## Interview follow-ups

**Q: Why add an origin shield if edges already cache?**

Edges are many and small, so long-tail objects miss at most PoPs; the shield aggregates those misses into one origin fetch per object per region and protects the origin during miss storms. It typically cuts origin traffic several-fold.

**Q: What can be cached beyond static files?**

HTML with short TTLs, API GET responses with careful keys, video segments, and page fragments. The question is always staleness tolerance and key correctness, not file type.

**Q: How does a CDN help dynamic, uncacheable requests?**

Anycast to a nearby PoP, TLS termination and resumption at the edge, and a private backbone to origin usually beat direct public-internet paths; connection reuse to origin also helps.

**Q: How do you invalidate at scale?**

Tag/surrogate-key purging for related objects, short TTLs with stale-while-revalidate for freshness, and versioned URLs for immutable assets so purging is rarely needed.

**Q: What origin capacity should you provision behind a CDN?**

For the miss stream at realistic worst-case hit ratio, including a cold-cache or purge event — not for average hit ratio. Shield and collapsing determine how bad that worst case is.

## Cheat sheet

- Edge = latency, shield = hit ratio + origin protection, origin = truth.
- Origin load = user rate × (1−edge hit) × (1−shield hit).
- Byte-hit ratio drives egress cost; watch it per content class.
- Cache keys and cookie handling decide safety of caching dynamic content.
- Purge by tag, version immutable assets, serve stale on origin error.

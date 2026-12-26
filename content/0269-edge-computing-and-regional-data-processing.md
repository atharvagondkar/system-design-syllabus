---
title: Edge computing and regional data processing
group: 13 · Architecture patterns
order: 269
---
# Edge computing and regional data processing

> 13.2 Tenancy, regions & platforms · Priority P2

## Definition

Edge computing moves computation and data closer to users or data sources — to CDN points of presence (PoPs), regional cloud zones, telecom sites, or on-device — instead of centralising everything in one region. Regional data processing is the milder form: run the full stack in several geographic regions, each serving nearby traffic, with selective replication between them. Both attack the same physics: the speed of light in fibre (~200 km/ms round-trip budget is roughly 1 ms per 100 km) makes distant round trips irreducibly slow.

## Intuition

Centralisation is simple and consistent; distance is the tax. A user in Sydney talking to a server in Virginia pays ~180–220 ms of pure propagation per round trip before any processing. If a request needs five sequential round trips, a second is gone. Edge design asks: which parts of this request truly need the global source of truth, and which can be answered, filtered, or aggregated near the user?

## Diagram

```
[Users/devices] --> [Edge PoP: cache + compute] --> [Regional origin]
   RTT ~= 2 x distance_km / 200 + processing; filter data at edge
```

## How it works / Formal theory

The spectrum runs: **CDN caching** of static and cacheable dynamic content at PoPs; **edge functions** (Cloudflare Workers, Lambda@Edge, Fastly Compute) running small stateless code at PoPs for auth checks, A/B assignment, header rewriting, personalisation; **regional active-active** stacks with data replication; and **device/IoT edge** where sensors pre-aggregate before uplink. Latency budgeting makes the case quantitative:

```
RTT_ms ~= 2 x distance_km / 200  (fibre, approx) + processing + queueing
Sydney->Virginia 15,700 km -> ~157 ms propagation alone
Sydney->Singapore 6,300 km -> ~63 ms; Sydney PoP -> <10 ms
```

Consistency is the hard part. Edge caches are eventually consistent with TTL or purge-based invalidation; edge key-value stores (Workers KV, DynamoDB Global Tables) replicate asynchronously with last-writer-wins or vector-clock conflict handling. Strong consistency across regions forces coordination latency back in — you cannot have global linearisability and local latency simultaneously (a direct CAP/PACELC consequence). Data-residency law (GDPR, and equivalents) adds a non-latency driver: personal data may have to be processed and stored within a jurisdiction, making regional partitioning mandatory rather than optional. Bandwidth economics matter too: filtering 99% of IoT telemetry at the edge can cut uplink cost by two orders of magnitude.

## Worked example

Hypothetical: a global news site, 50M page views/day, origin in one US region. HTML is personalised (logged-in header) but article bodies are identical for everyone. Design: cache article fragments at PoPs with 60 s TTL and stale-while-revalidate; edge function stitches the personalised header from a cookie/JWT without calling origin; images served from CDN with long TTLs and versioned URLs. Hypothetical numbers: cache hit ratio 92% cuts origin requests from ~580/s average (peaks 3,000/s) to ~45/s average; median TTFB for APAC readers falls from ~450 ms to ~60 ms. The failure mode to design for: a breaking-news correction must purge or version-bump the article URL, accepting up to 60 s of stale content elsewhere — an editorial decision, stated explicitly.

## Comparisons & trade-offs

| Approach | Latency win | Consistency | Complexity | Best for |
| --- | --- | --- | --- | --- |
| CDN cache only | Large for static | TTL-stale | Low | Media, static assets |
| Edge functions + KV | Large, dynamic | Eventual, LWW | Medium | Auth, routing, personalisation |
| Regional active-passive | Medium | Strong in primary | Medium | DR, residency |
| Regional active-active | Large | Eventual/conflict-prone | High | Global writes, low latency |
| On-device processing | Maximal | Local-first sync | High | IoT, privacy, offline |

## Failure modes & traps

- **Cache invalidation storms**: purging a hot object sends a thundering herd to origin; use request coalescing, stale-while-revalidate, and soft TTLs.
- **Split-brain writes** in active-active: two regions accept conflicting updates; without a conflict rule (LWW loses data silently) reconciliation becomes a product problem.
- **Edge code sprawl**: hundreds of PoPs running versions you cannot easily debug; observability and gradual rollout matter more, not less, at the edge.
- **Assuming edge = free**: per-request edge pricing plus KV replication can exceed a regional deployment for low-traffic regions.
- **Residency leakage**: logs, backups, and analytics exports quietly crossing borders even when the primary store is regional.
- Over-engineering: if 95% of users sit in one continent, one region plus a CDN beats a global active-active build.

## Interview follow-ups

**Q: How do you keep edge data fresh enough?** A: Match mechanism to staleness budget — TTL for tolerant content, purge/versioned URLs for corrections, stale-while-revalidate for latency, and never cache truly per-user sensitive responses shared.
**Q: Active-active conflict on the same record?** A: Decide per data type: LWW for presence, CRDTs for counters/collaborative state, single-writer home region for money-like data with async read replicas elsewhere.
**Q: Where does auth happen at the edge?** A: Verify JWT signature at the PoP with cached public keys; revocation is the weak point, so keep token lifetimes short and check a denylist only for sensitive routes.
**Q: Edge vs just adding regions?** A: Regions give full stacks and strong local consistency; edge gives finer granularity and lower latency for thin logic. Often CDN + 3 regions is the sweet spot.
**Q: What breaks first at 10x?** A: Origin shield capacity on cache misses, KV write replication lag, and purge propagation — measure hit ratio and origin load, not just edge latency.

## Cheat sheet

- Propagation floor: ~1 ms RTT per 100 km; count sequential round trips.
- Cache what is shared, compute thin logic at PoPs, keep money-like writes single-homed.
- Eventual consistency is the price of local latency (PACELC); name the conflict rule.
- Residency law can mandate regions regardless of latency.
- Protect origin: coalescing, stale-while-revalidate, versioned URLs.
- Measure hit ratio, origin QPS, and p95 TTFB by geography.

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

## Deep dive — derivations, edge cases and decision rules

Edge economics reduce to a latency budget and a hit-ratio equation. A request that needs $s$ sequential round trips to a distant origin pays at least $s$ times the propagation delay, so the value of moving logic to a point of presence scales with $s$, not with payload size; chatty protocols gain most. For cacheable content, origin load is the miss stream: if total request rate is $\lambda$ and hit ratio is $h$, origin sees $\lambda(1-h)$ plus revalidations, which means improving $h$ from $0.90$ to $0.95$ halves origin load, while improving it from $0.50$ to $0.55$ barely matters. Hit ratio itself follows from TTL and popularity: for an object requested at rate $\lambda_o$ with TTL $T$, a crude steady-state model gives hit probability near $1 - e^{-\lambda_o T}$ per PoP, so long-tail objects requested rarely at each PoP are effectively uncacheable no matter how generous the TTL.

$$\lambda_{\text{origin}}=\lambda(1-h), \qquad h_o \approx 1-e^{-\lambda_o T}, \qquad \text{latency} \geq s \cdot \frac{2d}{v}$$

Replication lag imposes the consistency side of the budget. If edge key-value writes propagate with lag $L$, then a read-your-writes violation window of length $L$ exists for users who move between PoPs or whose requests are routed inconsistently, and the probability of observing stale data is roughly the fraction of reads landing inside that window. Anycast routing changes make this worse in bursts: a BGP shift can move a whole city's traffic to a cold PoP where caches are empty and KV replicas are behind, producing a simultaneous latency and staleness spike that steady-state averages never show.

**Second hypothetical example.** Imagine, hypothetically, a retailer's product-price API serving 40,000 requests per second globally, with prices changing a few times per hour and a 30-second edge TTL. If the hit ratio reaches $h=0.96$, origin load is $40{,}000 \times 0.04 = 1{,}600$ requests per second, easily served by one regional tier, and median latency falls from a 140 ms transcontinental round trip to under 20 ms. Sensitivity check: halving the TTL to 15 seconds for fresher prices might drop $h$ to $0.92$, doubling origin load to 3,200 requests per second — still fine, but the doubling shows how origin capacity must be sized for the miss stream at the worst plausible hit ratio, not the average. If a sale event doubles traffic to 80,000 requests per second while a purge drops $h$ to $0.80$, origin load jumps to 16,000 requests per second, ten times the design point, which is why request coalescing and stale-while-revalidate are load-bearing, not decorative.

Edge cases beyond the standard list include cache-key poisoning through unnormalised headers or query parameters, where an attacker fragments the cache or stores a malicious variant under a victim's key. Personalised responses accidentally marked cacheable leak one user's data to others at PoP scale, a failure mode with no equivalent in a single-region design. Purge APIs have their own rate limits, so a legal erasure request affecting millions of objects cannot be executed instantly everywhere, and deletion propagation must be tracked per PoP. Edge functions inherit cold-start and CPU-time limits that bite exactly on the complex personalisation logic they were deployed for. Observability fragments too: logs from hundreds of PoPs arrive delayed and sampled, making a regional incident look like noise. Finally, failover concentration means losing one region dumps its traffic onto neighbours whose caches are cold for that population.

Decision rules: if a request needs several sequential origin round trips and users are far from origin, then move the chattiness to the edge or collapse it into one call, because propagation delay cannot be optimised away. If $h$ cannot exceed roughly $0.8$ for a content class, then do not count on the CDN to protect origin and size origin for near-full load. If data carries a read-your-writes expectation, then pin those reads to the home region or use session consistency tokens, because edge KV lag will otherwise surface as user-visible regressions. If residency law applies, then partition by jurisdiction first and optimise latency inside each partition, because a fast illegal response is still illegal.

### Sources
- [Cloudflare Workers documentation](https://developers.cloudflare.com/workers/)
- [Amazon CloudFront Developer Guide: Introduction](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/Introduction.html)

## Cheat sheet

- Propagation floor: ~1 ms RTT per 100 km; count sequential round trips.
- Cache what is shared, compute thin logic at PoPs, keep money-like writes single-homed.
- Eventual consistency is the price of local latency (PACELC); name the conflict rule.
- Residency law can mandate regions regardless of latency.
- Protect origin: coalescing, stale-while-revalidate, versioned URLs.
- Measure hit ratio, origin QPS, and p95 TTFB by geography.

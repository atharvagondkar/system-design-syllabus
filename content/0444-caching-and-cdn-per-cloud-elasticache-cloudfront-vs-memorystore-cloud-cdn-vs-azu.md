---
title: Caching and CDN per cloud: ElastiCache/CloudFront vs Memorystore/Cloud CDN vs Azure Managed Redis/Front Door CDN
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 444
---
# Caching and CDN per cloud: ElastiCache/CloudFront vs Memorystore/Cloud CDN vs Azure Managed Redis/Front Door CDN

> 18.3 Data, messaging & edge per cloud · Priority P1

## Definition

Caching and CDN services per cloud — ElastiCache (Redis/Valkey/Memcached) + CloudFront, Memorystore (Redis/Valkey) + Cloud CDN, Azure Managed Redis (successor to the retiring Azure Cache for Redis) + Front Door CDN — place data closer to compute or users to cut latency and origin load. The design work is invalidation, stampede protection and deciding what must never be cached.

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           |       ElastiCache/CloudFront vs        |
           | Memorystore/Cloud CDN vs Azure Managed |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

A cache is a bet that data will be re-read before it changes. CDN caching bets on geography (static and cacheable dynamic content at edge PoPs); in-memory caches bet on repeated hot keys near the application. Both fail the same way: stale data served confidently, or a thundering herd when a hot key expires.

## How it works

Patterns: cache-aside (app checks cache, loads on miss, populates), read-through/write-through (cache library manages loading), write-behind (async persistence, risky), and TTL-based expiry everywhere. Invalidation options in order of reliability: TTL (simple, bounded staleness), explicit purge/invalidate on write, versioned keys (deploy/data version in key), and event-driven invalidation via pub/sub or change streams.

- **CloudFront**: edge locations, Lambda@Edge/CloudFront Functions for request manipulation, origin shield to consolidate origin fetches, signed URLs/cookies for private content, cache policies separating cache key from origin headers.
- **Cloud CDN**: backed by global external load balancer, cache modes (static, force-cache, bypass), signed URLs, integration with Cloud Armor and Media CDN for streaming.
- **Front Door CDN**: anycast edge, rules engine for rewrite/redirect/header logic, Private Link origins, WAF integration; Azure CDN classic profiles being consolidated into Front Door.

Redis/Valkey tier: cluster mode sharding, replicas with automatic failover, persistence options (snapshots/AOF) — but treat cache as disposable; data structures (sorted sets, streams, pub/sub) tempt people into using it as a database without database durability discipline. Memorystore (Valkey/Redis) and Azure Managed Redis offer Redis/Valkey-compatible tiers with HA (Azure Cache for Redis is retiring; new Azure workloads should use Azure Managed Redis); ElastiCache adds Serverless scaling and Global Datastore cross-region replication.

```
hit_ratio_needed: origin_load = request_rate × (1 − hit_ratio)  → 95% hit ratio cuts origin load 20×
stampede_guard: request coalescing / lock per key / stale-while-revalidate with probabilistic early refresh
cache_key = tenant + resource + version + variant   (omitting tenant/variant = cross-user data leak)
```

Negative caching (caching 404/empty results briefly) protects origins from lookup storms for nonexistent keys. Jittered TTLs prevent synchronised expiry. Cache warming after deploys or failovers avoids cold-cache origin overload — a classic secondary outage.

Cache observability separates guessing from engineering: hit ratio by key prefix, eviction rate, memory fragmentation, hot-key detection, and CDN cache-status breakdown (hit, miss, expired, bypass) by path. Alert on hit-ratio collapse, which usually signals a deploy that changed cache keys or headers, before origin overload pages. Cache poisoning defences belong in the same review: only cache responses with explicit cache headers, strip Set-Cookie from shared-cacheable responses, and validate that error responses are cached briefly or not at all, so a transient origin failure is not memorised at the edge for every user.

## Worked example

Hypothetical e-commerce product pages: 50k rps peak, catalogue changes a few times per minute, personalised pricing for logged-in users. Design: CDN caches anonymous page shells and static assets (TTL 60 s + stale-while-revalidate, purge on catalogue publish), personalised fragments fetched via API and cached per-user at edge only with private cache headers — or not at all. Redis caches product aggregates and inventory counts with 5-second TTL plus event invalidation on stock changes; inventory display tolerates seconds of staleness, checkout revalidates against the database. Hit ratio target 95% at CDN, 90% in Redis; origin sized for miss traffic plus a cold-cache scenario at 3× miss rate. Stampede lock on the top-100 product keys during flash sales.

## Comparisons & trade-offs

| Dimension | AWS | GCP | Azure |
|---|---|---|---|
| CDN | CloudFront | Cloud CDN / Media CDN | Front Door CDN |
| In-memory cache | ElastiCache Redis/Valkey, Serverless | Memorystore Valkey/Redis | Azure Managed Redis |
| Edge compute | CloudFront Functions, Lambda@Edge | Cloud CDN + serverless backends | Front Door rules engine |
| Private origin | Origin access control, VPC origins | Private backends via LB | Private Link origins |
| Purge | Invalidations (paths/wildcards) | Cache invalidation API | Purge API/rules |

## Failure modes & traps

Caching authenticated/personalised responses in shared caches (data leak); cache key missing variant dimensions (language, currency, device); TTL-only invalidation for data with correctness requirements; hot-key stampede on expiry; Redis used as primary store without persistence/backup discipline; CDN origin overload after mass purge; negative results cached so long that new content appears broken.

## Interview follow-ups

**Q: How do you invalidate reliably?** A: Versioned keys or purge-on-write for correctness-critical data, TTL as backstop, event-driven invalidation where change streams exist; measure staleness, do not assume.

**Q: Cache stampede defences?** A: Request coalescing, per-key locks, stale-while-revalidate, probabilistic early expiration, jittered TTLs.

**Q: Redis cluster resharding/downtime?** A: Online resharding with replicas; clients must handle MOVED/ASK redirects; test failover behaviour of the client library.

**Q: What never gets cached?** A: Auth tokens validation results beyond seconds, payment state, anything where stale reads violate invariants — or cache with explicit risk sign-off.

**Q: Multi-region cache coherence?** A: Accept regional staleness with TTLs, replicate invalidation events, or pin writes to one region; strong coherence defeats the purpose.

## Deep dive — derivations, edge cases and decision rules

### Staleness probability and the real cost of a TTL

For a cached value updated as a Poisson process at rate $u$ and cached with TTL $\tau$, the probability that a random read is stale is approximately

$$\Pr[\text{stale}] \approx 1 - \frac{1 - e^{-u\tau}}{u\tau}, \qquad \text{origin QPS} = \lambda (1-h)$$

where $h$ is hit ratio and $\lambda$ request rate. When $u\tau$ is small, staleness grows roughly as $u\tau/2$: doubling TTL doubles stale reads while hit-ratio gains flatten, because most hits already occur early in the TTL window for popular keys. Origin shielding (CloudFront Origin Shield, Cloud CDN, Front Door) changes $h$ structurally by collapsing misses from many edge locations into one origin fetch per TTL window, so effective origin load for a hot object approaches $1/\tau$ fetches per second regardless of edge count. The same maths explains purge storms: invalidating a popular object everywhere simultaneously converts $h$ to zero at every edge at once, and origin load spikes to full $\lambda$ until caches refill.

### Second example: live sports scores

Take a hypothetical live-scores service: $2$ million concurrent viewers polling match state every $15$ seconds gives $\lambda \approx 133{,}000$ requests/second for perhaps $40$ concurrent matches. Caching each match state at the CDN with $\tau=5$ seconds and stale-while-revalidate yields origin load near $40/5 = 8$ fetches/second with origin shield, while viewers see scores at most about $5$ seconds stale — acceptable when broadcast delay is already $30$ seconds. Sensitivity: cutting TTL to $1$ second for a premium low-latency tier raises origin fetches to $40$/second, still trivial, but only because the object count is tiny; if the cached object becomes per-user fantasy-team state with $2$ million distinct keys, hit ratio collapses toward the repeat-read rate within $5$ seconds and origin load returns to a large fraction of $133$k QPS. The Redis tier behind the origin then matters: caching match aggregates with jittered $2$-second TTLs absorbs origin fetches, but a goal event invalidating all $40$ keys at once, exactly when polling spikes, is the stampede scenario to rehearse with request coalescing.

### Edge cases that leak or lie

Cache keys that omit language, currency, or experiment variant serve one cohort's response to another. Signed URLs cached by intermediaries outlive their intended audience. Error responses cached during an origin outage extend the outage at the edge after the origin recovers. Redis eviction under memory pressure silently converts a cache into a partial database if writes were assumed durable. Multi-region active-active caches with independent TTLs present different prices or scores by geography, which users screenshot and compare.

### Decision rules

- If $u\tau > 0.1$ for correctness-sensitive data, then shorten TTL or add purge-on-write; stale-read probability is already near $5\%$.
- If distinct cache keys approach request volume, then CDN caching will not save the origin; redesign keys toward shared objects or move caching to Redis.
- If a purge touches objects serving over $10\%$ of traffic, then stagger invalidation or pre-warm, never purge everything at peak.
- If personalised fields exist in a response, then split shared shell from private fragments before enabling shared caching.

Cache warming deserves a line in deployment runbooks. After a failover, a mass purge, or a key-format change, hit ratio starts near zero and origin load equals full request rate, which can take down the very tier the cache exists to protect. Warming strategies include replaying recent popular keys from access logs, ramping traffic gradually to a cold region, and keeping a stale copy servable while revalidation proceeds. Size origins for a defined cold-cache scenario — for example $3\times$ normal miss traffic for $15$ minutes — and test it, because untested cold-cache capacity is indistinguishable from no capacity.

### Sources

- [Amazon CloudFront cache expiration](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/Expiration.html)
- [Google Cloud Memorystore for Redis overview](https://docs.cloud.google.com/memorystore/docs/redis/memorystore-for-redis-overview)

## Cheat sheet

- CloudFront / Cloud CDN / Front Door; ElastiCache / Memorystore / Azure Managed Redis.
- Cache-aside + TTL + purge/versioned keys; jitter and stampede guards mandatory.
- Cache key includes tenant/variant; personalised data never in shared cache.
- Hit ratio maths sizes the origin; plan cold-cache load.
- Cache is disposable — durability belongs in the database.

## Primary sources


- AWS Documentation, Choosing an AWS compute service (EC2, Lambda, ECS/EKS, Fargate, Batch): https://docs.aws.amazon.com/decision-guides/latest/decision-guides/choosing-aws-compute-service.html?tag=sekin0c-20
- Google Cloud Documentation, Gemini Enterprise Agent Platform name changes (Vertex AI -> Agent Platform, Agent Engine -> Agent Runtime, Vertex AI Search -> Agent Search, Vector Search 2.0 -> Agent Retrieval): https://cloud.google.com/gemini-enterprise-agent-platform/vertex-ai-name-changes
- Microsoft Learn, What is Foundry IQ? (Azure AI Search is now Foundry IQ; agentic retrieval): https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/what-is-foundry-iq
- Microsoft Learn, Azure Cache for Redis retired features / retirement (migrate to Azure Managed Redis): https://learn.microsoft.com/en-us/azure/azure-cache-for-redis/cache-retired-features

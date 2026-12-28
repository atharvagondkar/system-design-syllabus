---
title: Cache layers: browser, CDN, app, distributed, DB buffer pool
group: 4 · Caching
order: 64
---

# Cache layers: browser, CDN, app, distributed, DB buffer pool

## Definition

Cache layers are the successive stores between a user and the source of truth, each closer, smaller, and faster than the next: browser cache, CDN edge, application in-process cache, distributed cache (Redis/Memcached), and the database's own buffer pool. A request is served by the first layer that holds a fresh copy. Layering multiplies hit ratios — each layer filters the misses of the previous — while multiplying coherence complexity, because every layer is another place stale data can live.

## Intuition

Water filtration in stages: a coarse screen, then finer filters, each removing most of what reaches it, so the final stage handles a trickle. Caches work the same way for read load. But unlike filters, each cache layer also remembers — and memories disagree. The design skill is deciding what each layer may hold, for how long, and how invalidation or TTLs keep the stack honest enough for the product's freshness needs.

## Diagram

```text
Browser cache -> CDN edge -> App-local cache -> Redis -> DB buffer pool
   0 ms           ~10 ms       ~0.01 ms        ~0.5 ms    disk/RAM
Each layer filters misses for the next; staleness can hide in any layer.
DB load = requests x product of (1 - hit ratio) per layer.
```

## How it works / Formal theory

Layer characteristics: browser cache (per user, zero network, controlled by Cache-Control/ETag, ideal for static assets with hashed URLs and immutable caching); CDN edge (shared across users in a region, milliseconds away, huge aggregate capacity, purgeable by tag); in-process app cache (nanosecond-to-microsecond access, no network, but per-instance coherence and memory pressure, sized in MBs to low GBs); distributed cache (shared across instances, sub-millisecond in-region, tens to hundreds of GB, the workhorse for sessions, computed results, and hot rows); database buffer pool (caches data pages/indexes transparently, hit ratio determines disk I/O, sized by RAM versus working set).

Hit-ratio multiplication: if browser serves 40% of repeat requests, CDN hits 90% of the rest, app-local 50% of what remains, and Redis 90% of that, the database sees 0.6 × 0.1 × 0.5 × 0.1 = 0.3% of original request volume. The same multiplication applies to staleness risk and debugging difficulty: a stale response could come from any layer, so observability (cache-status headers, per-layer hit metrics) is essential. TTLs should generally shorten as layers get closer to the user for mutable data, or use validation (ETag/If-None-Match) to make freshness checks cheap.

Placement decisions per data type: immutable assets belong in browser+CDN with year-long TTLs; public mutable content in CDN with short TTL+SWR; per-user session/profile data in Redis, maybe app-local with seconds TTL; expensive computations in Redis with explicit invalidation; reference data (config, feature flags) in-process with pub/sub invalidation. Negative results and error responses need layer-appropriate brief caching. The database buffer pool is not a substitute for application caching — it caches pages, not query results or computed objects, and every query still costs parsing, planning, and CPU.

```text
db_load_fraction = product over layers of (1 - hit_ratio_layer)
latency: browser 0ms < local ~0.01ms < Redis ~0.5ms < CDN ~10ms < DB query
staleness worst case ≈ sum of TTLs along the path (if each layer re-caches)
```

```text
Browser ─▶ CDN edge ─▶ app local cache ─▶ Redis ─▶ DB buffer pool ─▶ disk
 40% hit    90% of rest   50%              90%        pages in RAM
```

## Worked example

Hypothetical: a news site serves 200,000 page requests/s at peak. Browser caching of static assets removes most asset requests; CDN hits 92% of HTML requests with 30 s TTL+SWR; app instances cache assembled page fragments locally for 2 s, hitting 60% of CDN misses; Redis holds article bodies with 95% hit rate on the remainder. Database queries for article content fall to roughly 200,000 × 0.08 × 0.4 × 0.05 = 320/s, trivial for the primary. When editors publish a correction, tag purge clears CDN, Redis invalidation clears bodies, and local fragments expire within 2 s — worst-case stale visibility is seconds, which the product accepts. Without the local layer, Redis would see 16,000 requests/s, still fine; the local layer exists for latency and Redis-outage resilience, a deliberate trade.

## Comparisons & trade-offs

| Layer | Scope | Typical latency | Size | Coherence control |
|---|---|---|---|---|
| Browser | One user | 0 (local) | MBs | Cache-Control, ETag, hashed URLs |
| CDN edge | Region/global users | 5–30 ms | TBs aggregate | TTL, tag purge, SWR |
| App in-process | One instance | <0.1 ms | MBs–GBs | Short TTL, pub/sub invalidation |
| Distributed (Redis) | Fleet | 0.3–1 ms | GBs–100s GB | TTL, explicit delete, versioning |
| DB buffer pool | One DB node | Page access | RAM-sized | Automatic (transparent) |

## Failure modes & traps

- Caching the same mutable object at every layer with long TTLs, making staleness the sum of all of them and debugging a guessing game.
- In-process caches with no size bound or TTL, growing until GC pressure or OOM, and serving ancient data per instance.
- Assuming the DB buffer pool makes application caching unnecessary; query CPU and connection load remain.
- No per-layer hit metrics or cache-status headers, so nobody can tell which layer served a stale response.
- Personalised data cached in shared layers (CDN) under non-personalised keys.

## Interview follow-ups

**Q: How many layers is too many?**

When a layer's hit contribution is small but its staleness/debugging cost is real. Each layer should justify itself with measured hit ratio and latency saved.

**Q: Where should sessions live?**

Distributed cache (Redis) for shared access across instances, optionally a seconds-TTL local copy for hot sessions. Never browser-shared layers; cookies carry only the session ID.

**Q: How do TTLs compose across layers?**

Worst-case staleness adds up if each layer caches for its full TTL after fetching from the next. Set inner/outer TTLs against one freshness budget, or use validation/purge to cut through.

**Q: What is the buffer pool's hit ratio telling you?**

Whether the DB working set fits in RAM. Low buffer-pool hit ratio means disk-bound queries; fix with RAM, indexing, or reducing working set — application caching reduces query count, not page misses per query.

**Q: How do you debug a stale response across layers?**

Cache-status/age headers per layer, request IDs in logs, and per-layer hit metrics. Design this observability in from the start.

## Deep dive — derivations, edge cases and decision rules

Each layer is a filter with hit ratio $h_i$ conditioned on reaching it, so origin load is $R \prod_i (1 - h_i)$ for request rate $R$, and expected latency is a sum over layers of reach probability times layer latency. The conditioning is the subtle part: hit ratios are not independent, because a layer only sees the previous layer's misses, which are biased toward colder, newer, or more personalised objects. A Redis hit ratio measured on all traffic therefore overstates its value behind a CDN that already absorbed the popular public objects; the marginal value of layer $i$ is $R \prod_{j<i}(1-h_j) \cdot h_i$ requests removed, and that marginal figure, divided by the layer's cost and staleness risk, is the honest justification test. Freshness composes in the opposite direction: if layer $i$ may serve data aged up to $T_i$ and refills from the next layer at the end of its TTL, worst-case age at the user approaches $\sum_i T_i$, while expected age is smaller but hard to promise. Validation changes the algebra: an ETag revalidation converts a full refetch into a $304$ response, trading a round-trip for freshness, which suits layers where round-trips are cheap relative to payload size.

$$
R_{origin} = R \prod_i (1 - h_i), \qquad \text{age}_{max} \approx \sum_i T_i, \qquad E[\text{latency}] = \sum_i P(\text{reach } i)\, L_i
$$

Hypothetical sensitivity example, unlike the news site above: a travel search API receives $R = 40{,}000$ requests/s. Browser caching is irrelevant for API responses, a CDN caches public route pages with $h = 0.70$, app-local caches hold airport metadata with conditional $h = 0.80$, and Redis holds fare results with conditional $h = 0.60$. Origin load is $40000 \times 0.30 \times 0.20 \times 0.40 = 960$ requests/s. Sensitivity: if a marketing campaign shifts traffic to long-tail routes and CDN hit ratio falls to $0.40$, origin load doubles to $1{,}920$/s even though total traffic is unchanged, showing that hit-ratio mix, not volume, is the fragile variable. If Redis is removed entirely, origin load rises to $2{,}400$/s; if instead the local layer is removed, Redis traffic rises fivefold and origin sees $40000 \times 0.30 \times 0.40 = 4{,}800$/s. The local layer is thus worth more origin protection than its small size suggests, because it sits in front of Redis for metadata-heavy requests, but it also adds up to its TTL of staleness on airport closures, a safety-relevant field that arguably should bypass it.

Edge cases: negative and error responses cached at outer layers can mask recovery, for example a CDN caching a $503$ or an empty search result for minutes after the origin heals, so error TTLs should be seconds. Personalisation leaking into shared layers is a correctness and privacy failure, not a performance one; `Vary` headers and cache keys must include every dimension that changes the response, and authenticated responses default to private. Buffer-pool behaviour interacts with application caching: if Redis absorbs hot reads, the database working set shifts toward writes and cold reads, and buffer-pool hit ratio can fall even as total DB load falls, confusing capacity dashboards. Cache-layer outages cascade downward: losing Redis sends its miss stream, already filtered for coldness, to the database at the worst possible moment.

Decision rules: add a layer only if its measured marginal origin reduction exceeds $20\%$ or it cuts p95 latency by at least $30\%$ for a named request class; otherwise its staleness and debugging cost dominate. Allocate a written staleness budget across layers before setting TTLs, with $\sum T_i$ inside budget and outer mutable layers at or below inner ones unless purge exists. Cache errors and empty results for at most $5$--$30$ s. Emit per-layer hit, miss, and age headers on every response and alarm when any layer's conditional hit ratio drops $10$ points week over week. Size the database to survive the loss of any single cache layer at $70\%$ of peak traffic with admission control covering the rest.

### Sources

- [RFC 9111: HTTP Caching](https://datatracker.ietf.org/doc/html/rfc9111)
- [PostgreSQL documentation](https://www.postgresql.org/docs/)

## Cheat sheet

- Layers multiply hit ratios: DB sees product of miss fractions.
- Browser → CDN → local → Redis → buffer pool: closer = faster, smaller, staler-riskier.
- Assign data types to layers by mutability and sharing scope.
- TTLs compose into worst-case staleness; budget them together.
- Per-layer metrics and cache-status headers are mandatory observability.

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

## Cheat sheet

- Layers multiply hit ratios: DB sees product of miss fractions.
- Browser → CDN → local → Redis → buffer pool: closer = faster, smaller, staler-riskier.
- Assign data types to layers by mutability and sharing scope.
- TTLs compose into worst-case staleness; budget them together.
- Per-layer metrics and cache-status headers are mandatory observability.

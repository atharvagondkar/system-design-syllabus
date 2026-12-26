---
title: Read-through and refresh-ahead caches
group: 4 · Caching
order: 67
---

# Read-through and refresh-ahead caches

## Definition

Read-through caching makes the cache responsible for loading data on a miss: the application asks the cache, and the cache (via a registered loader) fetches from the database, stores, and returns the value. Refresh-ahead proactively reloads entries before they expire, typically when a read arrives within a refresh window near TTL expiry, serving the current value while asynchronously fetching a fresh one. Both move cache-management logic from application code into the cache layer or library.

## Intuition

Cache-aside is cooking from your own pantry list; read-through is a stocked vending machine that restocks itself when a slot empties — you just press the button. Refresh-ahead is the machine restocking popular items before they run out, so nobody ever faces an empty slot. The convenience is real, and so is the coupling: the machine must know your suppliers, recipes, and what to do when the supplier is closed.

## Diagram

```text
Read-through:  App --> Cache library --miss--> Loader --> DB
               app sees one API; cache owns fetching/population
Refresh-ahead: hot key near TTL expiry -> background reload
               readers never wait for expiry; wasted reloads if cold
```

## How it works / Formal theory

Read-through implementations (Ehcache, Hazelcast, Oracle Coherence, some Redis client libraries with loader abstractions) centralise loading logic, stampede protection, and negative caching in one tested place instead of every call site. The loader must be idempotent and handle DB failure policy: propagate error, serve stale, or return null. The pattern fits homogeneous key-value access patterns — entity by ID — and fits poorly when 'loading' involves assembling data from multiple sources with request-specific context, where cache-aside's explicitness wins. Operationally, the cache tier now needs DB credentials and connection pools, changing security and capacity planning.

Refresh-ahead targets hot keys with predictable read rates: if an entry is read frequently and TTL is 60 s with a 10 s refresh window, reads in the last 10 s trigger one async reload while serving current data, so expiry never causes a synchronous miss or stampede. The cost is wasted refreshes for keys that stop being read — mitigated by only refreshing keys accessed within the window (access-driven) rather than all keys. It is essentially stale-while-revalidate implemented inside the cache. Combined with TTL jitter, refresh-ahead keeps hot-key latency flat and origin load smooth at roughly one fetch per TTL per key.

Consistency semantics are unchanged from cache-aside — TTL-bounded staleness, invalidation on write still required — but the failure modes shift: loader bugs affect all readers, refresh storms can occur if many keys share expiry and refresh windows, and debugging 'why is this value here' requires cache-layer observability. Modern libraries increasingly offer both patterns; the choice is about where loading logic lives and how uniform access patterns are.

```text
read-through: app -> cache -> (miss) loader -> DB -> store -> return
refresh-ahead: read in last W seconds of TTL -> serve current + async reload
origin load for hot key ≈ 1 fetch / TTL (smooth, no expiry cliff)
```

```text
App ─▶ Cache GET k ─hit─▶ return
              └miss─▶ loader ─▶ DB ─▶ store ─▶ return
Near expiry + read ─▶ serve current, background refresh replaces entry
```

## Worked example

Hypothetical: a feature-flag/config service reads 200 keys at 50,000 requests/s total from app instances. With plain TTL expiry, each key's expiry causes a burst of synchronous DB loads and latency spikes visible in p99. Read-through with refresh-ahead (TTL 60 s, refresh window 15 s, access-driven) keeps values perpetually warm: each key reloads about once a minute in the background, DB load is roughly 200/60 ≈ 3 queries/s, and read latency never includes a DB round-trip. When config changes, explicit invalidation plus the 60 s TTL bound propagation; emergency flag flips use pub/sub push instead, because even 60 s is too slow for a kill switch — the pattern handles steady state, not emergencies.

## Comparisons & trade-offs

| Pattern | Loading logic | Miss latency | Stampede risk | Fits |
|---|---|---|---|---|
| Cache-aside | Application | DB latency on miss | Needs coalescing | Assembled/complex objects |
| Read-through | Cache + loader | DB latency on miss | Loader can coalesce | Uniform entity-by-ID access |
| Refresh-ahead | Cache, before expiry | ~Never for hot keys | Minimal | Hot, predictable keys |
| Stale-while-revalidate | App/CDN layer | Never blocks | One async refresh | HTTP/CDN caching |
| Write-through + read-through | Cache both ways | Low | Low | Store-managed cache tiers |

## Failure modes & traps

- Loaders that assemble data with request-specific authorisation, leaking context across readers of the same key.
- Refresh-ahead on all keys regardless of access, wasting origin load refreshing entries nobody reads.
- Synchronised TTLs making refresh windows align into periodic origin storms; jitter still applies.
- Cache tier holding DB credentials without the security review that implies.
- Assuming refresh-ahead removes the need for invalidation on writes; it only smooths expiry.

## Interview follow-ups

**Q: Read-through or cache-aside for a new service?**

Cache-aside for flexibility and explicit control, especially with assembled objects. Read-through when access is uniform entity-by-ID and the library's stampede/negative-caching handling saves repeated code.

**Q: How does refresh-ahead differ from SWR?**

Same idea, different layer: SWR is HTTP/CDN semantics serving stale while revalidating; refresh-ahead is cache-library behaviour reloading before expiry. Both trade bounded staleness for flat latency.

**Q: What refresh window size?**

Long enough that a hot key is certainly read within it (window × read rate >> 1), short enough to limit wasted refreshes. 10–25% of TTL is a common starting point.

**Q: Loader failure policy?**

Serve stale if available, else propagate a retryable error with backoff; never cache failures as values except brief negative entries for genuine not-found.

**Q: Does read-through help cold start?**

No — first reads still miss. Warming jobs or traffic ramping handle cold start; refresh-ahead only maintains warmth once established.

## Cheat sheet

- Read-through: cache owns loading via loader; app just asks.
- Refresh-ahead: reload hot keys before expiry, access-driven, jittered.
- Origin load for hot keys ≈ 1/TTL, latency never pays DB round-trip.
- Uniform access patterns fit; assembled/contextual data favours cache-aside.
- Invalidation on write and emergency push paths still required.

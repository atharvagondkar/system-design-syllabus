---
title: Cache-aside (lazy loading) pattern
group: 4 · Caching
order: 65
---

# Cache-aside (lazy loading) pattern

## Definition

Cache-aside, or lazy loading, is the pattern where the application checks the cache first; on a miss it loads from the database, populates the cache, and returns the value; on writes it updates the database and invalidates (deletes) the cache entry. The cache is a passive store the application manages explicitly, unlike read-through/write-through where the cache itself talks to the database. It is the most widely used caching pattern because it is simple, resilient to cache failure, and caches only what is actually read.

## Intuition

Like a desk drawer for frequently used files: check the drawer, if absent fetch from the archive and put a copy in the drawer, and when a file is updated in the archive, throw away the drawer copy so the next reader fetches fresh. The drawer never talks to the archive itself — you do. That explicitness is the pattern's strength (full control, cache is optional) and its burden (every read/write path must implement the protocol correctly).

## Diagram

```text
App --get k--> Cache --hit--> return
                 | miss
                 v
               DB SELECT --> Cache SET k (TTL) --> return
Write: update DB, delete cache key; next read repopulates.
Cache down: fall through to DB (size/admission must survive it).
```

## How it works / Formal theory

Read path: GET key → hit: return; miss: query DB, SET key with TTL, return. Write path ordering matters: update DB then delete cache (not update cache) is the standard, because deleting is idempotent and avoids two concurrent writers leaving the cache with the older value. The known race: reader misses, reads old DB value, writer updates DB and deletes cache, reader then SETs the old value — stale until TTL. Mitigations: short TTLs as backstop, versioned values, or delayed double-delete. In practice the race window is small and TTL bounds the damage, which is why cache-aside plus TTL is the pragmatic default.

Failure behaviour is a major virtue: if Redis dies, reads fall through to the database (slower, but correct), provided the database can absorb the load or admission control sheds it — the cache must not become a hard dependency whose failure is total. Stampede risk on hot-key miss is handled with coalescing/locks or stale-while-revalidate at the app layer. Cache-aside also naturally handles complex objects: the application caches assembled DTOs, computed results, and joined data that no transparent cache could produce.

Costs: every miss pays cache lookup + DB query + cache write; first reads are always slow (cold start after deploy or flush); and the application code owns key design, TTL choice, and invalidation on every write path — missing one write path (a batch job, an admin tool) leaves stale entries until TTL. Negative caching (caching 'not found' briefly) prevents penetration by repeated lookups of non-existent keys, with care to invalidate on creation.

```text
read: GET cache -> miss -> SELECT db -> SET cache (TTL) -> return
write: UPDATE db -> DEL cache   (delete, do not update, to avoid stale-write races)
staleness bound = TTL (race windows included)
```

```text
App ─▶ Redis GET k ─hit─▶ return
        └miss─▶ DB SELECT ─▶ Redis SET k TTL=300 ─▶ return
Write: DB UPDATE ─▶ Redis DEL k
```

## Worked example

Hypothetical: a product catalogue service reads product details 60,000 times/s; the database can sustain 5,000 such queries/s. Cache-aside with Redis and 5-minute TTLs achieves a 97% hit ratio in steady state, so DB read load is about 1,800/s — comfortable. Price updates write the DB and delete the key; the next read repopulates. During a Redis failover lasting 30 s, reads fall through: DB load spikes toward 60,000/s, so admission control sheds catalogue reads to a degraded static response for part of traffic while the cache warms — the failure plan, not hope, determines whether cache loss is an incident or an outage. Cold-start after a full flush is similarly managed by warming top products and ramping traffic.

## Comparisons & trade-offs

| Pattern | Who loads cache | Write handling | Cache failure | Complexity |
|---|---|---|---|---|
| Cache-aside | Application on miss | DB update + cache delete | Fall through to DB | App owns protocol |
| Read-through | Cache library/store | Varies | Depends on store | Loader integration |
| Write-through | Cache on write | Cache + DB synchronously | Writes may fail | Consistency, latency |
| Write-back | Cache, async to DB | Cache first, flush later | Data-loss risk | Highest |
| Refresh-ahead | Background before expiry | With invalidation | Stale serving | Prediction of hot keys |

## Failure modes & traps

- Updating the cache on write instead of deleting, allowing concurrent writers to leave stale values cached.
- Forgetting a write path (batch job, admin script, second service) that bypasses invalidation, leaving stale data until TTL.
- No TTL backstop, so any invalidation bug becomes permanent staleness.
- Treating cache as a hard dependency: Redis outage becomes full outage because DB cannot absorb fall-through load.
- Caching without negative entries, letting repeated lookups of non-existent keys penetrate to the DB every time.

## Interview follow-ups

**Q: Delete or update cache on write?**

Delete. It is idempotent, avoids concurrent-writer stale-value races, and the next read repopulates with the committed value. Update-in-place only with versioning/CAS discipline.

**Q: What is the cache-aside race and how bad is it?**

A reader can re-cache a pre-write value after the writer's delete. Window is small; TTL bounds staleness. For strict freshness use versioned keys or write-through.

**Q: How do you survive cache loss?**

Admission control/load shedding toward DB, request coalescing, warming hot keys, and DB headroom. Plan fall-through load explicitly; do not discover it during failover.

**Q: When is cache-aside the wrong pattern?**

When reads must never be stale, when write-heavy data is rarely re-read (cache pollution), or when a transparent store-managed cache fits better. Also for data larger than cache economics allow.

**Q: How do you cache assembled/computed objects?**

Cache-aside is ideal: application builds the DTO/result on miss and caches it under a versioned key, invalidating on constituent changes or by TTL.

## Cheat sheet

- App-managed: read-through on miss by hand; write = DB update + cache delete.
- TTL is the staleness backstop for races and missed invalidations.
- Cache failure falls through to DB — plan admission control for it.
- Negative caching stops penetration by non-existent keys.
- Caches only what's read; ideal for assembled/computed objects.

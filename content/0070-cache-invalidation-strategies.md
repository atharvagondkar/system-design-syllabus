---
title: Cache invalidation strategies
group: 4 · Caching
order: 70
---

# Cache invalidation strategies

## Definition

Cache invalidation is removing or updating cached copies when source data changes, so readers stop seeing stale values. Strategies include TTL expiry (passive), explicit delete/update on write, versioned keys (change the key instead of the value), tag-based purging (invalidate groups), and event-driven invalidation via change streams or pub/sub. The famous difficulty is not the mechanism but completeness: every write path, every cache layer, and every replica must be covered, or some reader somewhere sees the old value.

## Intuition

Updating a phone number is easy; ensuring every printed directory, sticky note, and contact list reflects it is the hard part. Caches are sticky notes at scale. TTLs are agreeing sticky notes expire weekly. Explicit invalidation is phoning everyone who has a note. Versioned keys are issuing a new directory edition and telling people to use it. Each strategy trades freshness, complexity, and failure modes differently, and real systems layer several.

## Diagram

```text
Write --> DB updated --> invalidate: delete key / purge tag / bump version
Readers: next read repopulates (cache-aside) or sees new versioned key
Layers to cover: local, Redis, CDN, search index, derived aggregates
TTL is the safety net when an invalidation is missed.
```

## How it works / Formal theory

Delete-on-write with cache-aside is the baseline: update DB, delete cache key, next read repopulates. Its gaps: other layers (CDN, local caches) need their own invalidation or short TTLs; derived/aggregated entries (lists containing the entity, search results, counts) must also be invalidated, which requires knowing dependencies — tag-based invalidation (surrogate keys in CDNs, tag sets in Redis) exists precisely for this: entries carry tags like product:123, and purging the tag evicts all entries containing it. The cost is tag-index memory and purge fan-out for popular tags.

Versioned keys avoid invalidation races: key includes a version (product:123:v42) bumped on write, or content hash for immutable assets; old versions age out via TTL/eviction. This is how static assets and CDN objects achieve perfect freshness without purge propagation delays, at the cost of storing versions and updating pointers. Event-driven invalidation via CDC (Debezium streaming DB changes) or transactional outbox events decouples writers from cache topology: any write, from any path, emits a change event that invalidates all layers — the most complete approach, with eventual consistency bounded by stream lag (usually sub-second to seconds).

Race conditions deserve respect: the cache-aside repopulation race can resurrect stale values after delete; delayed double-delete, versioned values with compare-and-set, or short TTL backstops bound it. Invalidation storms are the dual risk: a bulk update invalidating millions of keys causes a miss storm on origin; mitigate with rate-limited purges, SWR serving during repopulation, and warming. Measure invalidation lag and stale-read rate as product metrics, not just cache hit ratio.

```text
delete-on-write: UPDATE db; DEL key (next read repopulates)
versioned keys: key:vN, bump N on write; old versions expire by TTL
tag purge: entries tagged product:123 evicted together; cost = tag fan-out
```

```text
Write ─▶ DB commit ─▶ outbox/CDC event ─▶ invalidate Redis + CDN tags + local pub/sub
Fallback: TTL bounds staleness if any invalidation path fails
```

## Worked example

Hypothetical: a marketplace updates a product's price. The price appears in Redis product entry, CDN product page, category listing pages, search index, and app-local fragments. Delete-on-write handles the Redis entry; CDN tag purge (tag product:123) clears product and listing pages; search index updates via CDC stream with about 2 s lag; local fragments expire within 5 s TTL. Worst-case stale price display is about 5 s, and checkout revalidates synchronously so no order is placed at a stale price. A bulk price update touching 500,000 products is rate-limited to purge 5,000 tags/s with SWR enabled, avoiding a self-inflicted origin stampede while still converging in 100 s.

## Comparisons & trade-offs

| Strategy | Freshness | Completeness | Cost/complexity | Fits |
|---|---|---|---|---|
| TTL only | Bounded by TTL | Automatic | Minimal | Display data, safety net |
| Delete-on-write | Immediate (one layer) | Write paths must all comply | Low | Cache-aside CRUD |
| Versioned keys | Immediate via pointer | Pointer must update | Storage of old versions | Assets, config, documents |
| Tag purge | Seconds (propagation) | Groups/derived entries | Tag index, fan-out | CDN, listings, aggregates |
| CDC/outbox events | Stream lag | All write paths covered | Pipeline to operate | Multi-layer, many writers |

## Failure modes & traps

- Invalidating the entity key but not derived entries — lists, counts, search results — that embed it.
- Write paths that bypass the application (scripts, batch jobs, other services) skipping invalidation entirely.
- Assuming CDN purge is instant and global; propagation takes seconds and must fit the freshness budget.
- Bulk invalidation without rate limiting or SWR, stampeding origin with simultaneous misses.
- No TTL backstop, so one missed invalidation serves stale data forever.

## Interview follow-ups

**Q: Delete or update the cached value on write?**

Delete, to avoid concurrent-writer races leaving older values cached. Update-in-place needs versioning/CAS and is rarely worth it outside write-through stores.

**Q: How do you invalidate derived data like listings?**

Tag entries with constituent entity IDs and purge by tag, or version listing keys by a generation counter bumped on relevant writes. Dependency tracking is the core design work.

**Q: When is CDC-based invalidation worth it?**

When many writers/layers exist and completeness matters more than sub-second freshness. It covers bypassing write paths that application-level invalidation misses.

**Q: How do versioned keys help CDNs?**

New content gets a new URL/key, so no purge propagation is needed and old copies are harmless. Requires pointer updates (HTML referencing new asset URLs) and storage for old versions.

**Q: What freshness can you honestly promise?**

Worst case = max over layers of (invalidation lag or TTL). State it as a budget, measure stale-read rate, and revalidate synchronously where correctness demands it.

## Cheat sheet

- Layer strategies: TTL backstop + delete-on-write + tags/versioning + CDC events.
- Derived entries need dependency tags; entity-only invalidation is incomplete.
- Versioned keys sidestep purge propagation; old versions expire naturally.
- Rate-limit bulk purges and serve stale during repopulation.
- Promise a staleness budget; revalidate synchronously for correctness.

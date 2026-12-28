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

## Deep dive — derivations, edge cases and decision rules

Invalidation completeness can be modelled as a coverage problem. Suppose a value lives in $L$ places, counting derived entries, and each place is invalidated correctly with probability $p_i$ per write, independently. The probability that at least one stale copy survives a write is $1 - \prod_i p_i$, which grows quickly: five layers at $99\%$ each still leave about $4.9\%$ of writes with a surviving stale copy somewhere. TTL backstops convert that survival into bounded staleness rather than permanence, so expected stale exposure per write is roughly survival probability times residual TTL times read rate of the surviving copy. Tag-based purging changes the unit of work: purging a tag with fan-out $F$ evicts $F$ entries, and repopulation load afterwards is bounded by read rate into those entries, so purge rate limits must satisfy $\text{purge rate} \times F \le$ origin repopulation capacity. Versioned keys sidestep coverage by making stale copies unreachable, shifting the problem to pointer propagation, whose lag is usually smaller and easier to measure than purge completeness. CDC-based invalidation raises every $p_i$ toward $1$ by deriving events from the database commit itself, at the cost of stream lag $\ell$, so freshness becomes $\ell$ plus per-layer apply time.

$$
P(\text{stale copy survives}) = 1 - \prod_{i=1}^{L} p_i, \qquad \text{purge load} \approx \text{purge rate} \times F
$$

Hypothetical sensitivity example, unlike the marketplace price case above: a university portal caches student records in Redis, a CDN-served profile page, app-local fragments, a search index, and a reporting aggregate, so $L = 5$. Application-level delete-on-write covers Redis reliably, $p = 0.999$, but CDN purge succeeds $98\%$ within a minute, local fragments rely on $10$ s TTL, search indexing lags, and the aggregate rebuilds hourly. A grade correction therefore has a surviving stale copy with probability of at least a few percent, dominated by the weakest layers, and the aggregate guarantees up to an hour of stale reporting regardless. Sensitivity: adding CDC events that invalidate Redis, CDN tags, and local pub/sub raises those $p_i$ to about $0.999$ with lag under $2$ s, but the hourly aggregate still caps reporting freshness; the honest promise becomes seconds for student-facing views and one hour for reports, stated separately. If enrolment week multiplies writes by $20$, purge fan-out for popular course tags, $F$ up to $40{,}000$ cached pages, forces purge rate limiting to a few tags per second or origin repopulation becomes the outage.

Edge cases: invalidation messages can arrive out of order, so a delayed delete for version $v$ must not evict a freshly repopulated version $v+1$; version-stamped deletes or compare-and-delete semantics prevent this. Dual-write inconsistency, updating database and publishing invalidation non-atomically, loses events on crash between the two; the transactional outbox exists precisely to close that gap. Bulk invalidation after a schema or pricing change can evict a large fraction of the cache at once, converting a correctness operation into a self-inflicted cold start; staged purges with SWR are mandatory. Derived data with many-to-many dependencies, such as recommendation lists, may have tag fan-out so large that invalidation is impractical, pushing design toward short TTLs or versioned generations instead. Privacy deletions are the hard edge: erasure requests must reach every layer including backups and indexes, where TTL backstops are not an acceptable answer.

Decision rules: enumerate every place a value lives, including derived entries, before choosing a strategy, and assign each a mechanism and a measured lag. Pair every explicit invalidation with a TTL backstop sized to the staleness budget. Rate-limit purges so purge rate times fan-out stays below $50\%$ of origin repopulation capacity, and enable stale-while-revalidate during bulk purges. Adopt CDC or outbox events when writers exceed a handful of services or when bypassing write paths exist. Use versioned keys for assets, documents, and configuration where pointer updates are cheap. Measure stale-read rate and invalidation lag as product metrics with alerts, and revalidate synchronously at any point where a stale value would cause a wrong transaction.

### Sources

- [Debezium documentation](https://debezium.io/documentation/)
- [Redis documentation](https://redis.io/docs/latest/)

## Cheat sheet

- Layer strategies: TTL backstop + delete-on-write + tags/versioning + CDC events.
- Derived entries need dependency tags; entity-only invalidation is incomplete.
- Versioned keys sidestep purge propagation; old versions expire naturally.
- Rate-limit bulk purges and serve stale during repopulation.
- Promise a staleness budget; revalidate synchronously for correctness.

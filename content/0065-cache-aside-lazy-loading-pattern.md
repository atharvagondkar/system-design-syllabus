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

## Deep dive — derivations, edge cases and decision rules

Cache-aside performance follows from read rate and TTL. For a key read as a Poisson process at rate $r$ with TTL $T$ and coalesced misses, each TTL window contains about $rT$ reads of which roughly one is the repopulating miss, giving hit ratio $h \approx 1 - 1/(rT)$ when $rT \gg 1$ and near zero when $rT \lesssim 1$. Memory is therefore spent profitably only on keys with $rT$ comfortably above $1$; caching the long tail at short TTL buys almost no hits. The stale-resurrection race can also be quantified: a reader must miss, read the old database value, and write the cache after a concurrent writer's delete. If the reader's miss-to-set interval is $\Delta$ and writes to that key occur at rate $w$, the probability a given repopulation races a write is approximately $w\Delta$ for small $w\Delta$. With $\Delta = 20$ ms and one write per minute, that is about $0.03\%$ of repopulations, each stale for at most one TTL; with writes every second, it is $2\%$, and versioned values or shorter TTLs stop being optional. Expected stale reads per incident scale with $r \cdot T_{remaining}$, which is why hot keys deserve stricter treatment than cold ones.

$$
h \approx 1 - \frac{1}{rT} \quad (rT \gg 1), \qquad P(\text{resurrection race}) \approx w\,\Delta, \qquad \text{stale reads} \approx r \cdot T
$$

Hypothetical sensitivity example, distinct from the product catalogue above: a banking app caches account-summary DTOs read $r = 3$ times/s per active account with $T = 30$ s, so $rT = 90$ and $h \approx 98.9\%$; database summary queries fall from $3$/s to about $0.033$/s per account. Across $200{,}000$ concurrently active accounts that is roughly $6{,}700$ repopulations/s, a number that surprises teams who estimated from hit ratio alone: aggregate miss load is active keys divided by TTL. Lengthening $T$ to $120$ s quarters repopulation load to about $1{,}700$/s but quadruples worst-case stale balance display after a transfer that bypasses invalidation, say from an external payment rail. Sensitivity to the race: transfers write at $w = 0.05$/s for busy accounts and $\Delta = 50$ ms under load, so $w\Delta = 0.25\%$ of repopulations resurrect a pre-transfer summary, visible for up to $120$ s unless the DTO carries a version checked against a per-account version counter on read.

Edge cases: thundering repopulation after a flush or failover turns the $keys/T$ steady miss rate into a spike orders of magnitude larger, so warming and admission control are part of the pattern, not extras. Large values amplify miss cost: caching a $2$ MB assembled report means every miss pays database assembly plus a large cache write, and eviction churn can make hit ratio collapse. Key design errors, such as including a timestamp or session id in the key, silently reduce $r$ per key to near zero while dashboards still show a healthy cache. Negative entries need creation invalidation, or a newly created entity stays invisible for the negative TTL. Finally, delete-on-write only works if every writer deletes; a second service writing the same tables is the classic completeness hole.

Decision rules: cache a key class only if measured $rT \ge 10$, implying hit ratio at least about $90\%$, or justify it by miss cost rather than hit ratio. Budget aggregate repopulation load as $\text{active keys}/T$ and keep it below $30\%$ of database read capacity. If $w\Delta > 0.1\%$ for a data class, or stale reads $rT$ would exceed a product tolerance, use versioned values, delayed double-delete, or write-through instead of plain delete. Set negative TTLs to $5$--$30$ s with invalidation on create. Alarm on miss rate and repopulation latency per key class, and rehearse full-cache loss quarterly with load shedding armed.

### Sources

- [Azure Architecture Center: Cache-Aside pattern](https://learn.microsoft.com/en-us/azure/architecture/patterns/cache-aside)
- [Redis documentation](https://redis.io/docs/latest/)

## Cheat sheet

- App-managed: read-through on miss by hand; write = DB update + cache delete.
- TTL is the staleness backstop for races and missed invalidations.
- Cache failure falls through to DB — plan admission control for it.
- Negative caching stops penetration by non-existent keys.
- Caches only what's read; ideal for assembled/computed objects.

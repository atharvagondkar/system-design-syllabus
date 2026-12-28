---
title: Cache penetration, breakdown and avalanche
group: 4 · Caching
order: 72
---

# Cache penetration, breakdown and avalanche

## Definition

Cache penetration is repeated requests for data that does not exist, so every request misses cache and hits the database. Cache breakdown is a hot key expiring and stampeding the backend (the stampede failure). Cache avalanche is mass simultaneous expiry or cache-tier failure sending the entire working set's load to the database at once. The three are often taught together because they share a symptom — database overload despite having a cache — but have distinct causes and fixes.

## Intuition

Three ways a dam fails to protect the town. Penetration: water flows through holes that were never plugged — requests for non-existent data bypass cache by design. Breakdown: one section of the dam gives way under concentrated pressure — the hot key. Avalanche: the whole dam disappears at once — every key expires together or the cache tier dies. Diagnosing which failure you have matters, because plugging holes, reinforcing a section, and building a second dam are different work.

## Diagram

```text
Penetration: queries for non-existent keys always miss --> DB
             fix: negative caching, bloom filter guard
Breakdown:   one hot key expires --> stampede (see coalescing)
Avalanche:   many keys expire together / cache dies --> DB flood
             fix: TTL jitter, multi-layer cache, admission control
```

## How it works / Formal theory

Penetration defences: negative caching (store 'not found' with short TTL, invalidate on creation), request validation (reject malformed IDs before cache/DB), and Bloom filters guarding the keyspace — a compact probabilistic set of existing keys; if the filter says absent, return not-found without touching DB, accepting false positives (saying present when absent) at a tuned rate around 0.1–1% for ~10 bits per key. Bloom filters need rebuilding/updates as keys are created (counting Bloom or periodic rebuilds) and suit large, relatively stable keyspaces. Attack traffic enumerating random IDs is the adversarial form; rate limiting and authentication help at the edge.

Breakdown is the hot-key stampede: coalescing, SWR, early refresh, and never expiring the hottest keys without protection (or replicating them). Avalanche defences: TTL jitter so mass-written keys do not expire together, cache tier HA (replication, clustering, multi-AZ) so one node loss is partial, admission control and load shedding toward the database, circuit breakers that serve degraded responses when DB is saturated, and cache warming/gradual traffic ramping after incidents. The database must be sized or protected for plausible cache-miss rates, not just steady-state hit ratio — a 95% hit ratio means cache loss is a 20× DB load multiplier.

Monitoring distinguishes them: penetration shows high miss rate with many distinct non-existent keys and DB queries returning empty; breakdown shows miss spikes on specific hot keys; avalanche shows fleet-wide miss-rate jump correlated with expiry alignment or cache node loss. Each needs its own alarm and runbook, because the mitigations do not substitute for one another.

```text
penetration: miss_rate high, keys non-existent -> negative cache / Bloom filter
breakdown: one hot key expires -> coalescing / SWR / early refresh
avalanche: mass expiry or cache loss -> jitter, HA, shedding; DB load x 1/(1-hit_ratio)
```

```text
Random IDs ─▶ cache miss ─▶ DB (penetration)   Bloom filter ─▶ reject before DB
All TTLs aligned ─▶ simultaneous expiry ─▶ DB flood (avalanche)   jitter prevents
```

## Worked example

Hypothetical: an API caches product lookups with 96% hit ratio; DB handles 4,000 queries/s of misses. Three incidents in one quarter illustrate the taxonomy. First, a scraper enumerates random product IDs at 30,000/s; all miss cache and DB, DB CPU saturates — penetration, fixed by negative caching plus a Bloom filter of valid IDs and edge rate limiting. Second, a viral product's key expires under 25,000 reads/s and stampedes — breakdown, fixed by single-flight and SWR. Third, a deploy warms 1 million keys with identical 1-hour TTLs; they expire together, miss rate jumps to 70%, DB load rises 17× — avalanche, fixed by ±20% TTL jitter and miss-rate admission control. Same symptom each time, three different fixes.

## Comparisons & trade-offs

| Failure | Cause | Signature | Primary fixes |
|---|---|---|---|
| Penetration | Non-existent keys requested repeatedly | Misses with empty DB results, many distinct keys | Negative caching, Bloom filter, validation, rate limits |
| Breakdown | Hot key expiry/eviction | Miss spike on few keys, duplicate regeneration | Coalescing, SWR, early refresh, replication |
| Avalanche | Mass expiry or cache tier loss | Fleet-wide miss-rate jump | TTL jitter, cache HA, shedding, warming, DB headroom |
| (Pollution) | Cold/scan keys evict hot set | Hit ratio decay after batch jobs | LFU/TinyLFU admission, separate caches |

## Failure modes & traps

- No negative caching, so every lookup of a deleted/non-existent ID costs a DB query forever.
- Bloom filter never updated as new keys are created, rejecting legitimate new entities as non-existent.
- Bulk cache warming with identical TTLs, scheduling an avalanche for exactly one TTL later.
- Database sized only for steady-state miss rate, with no shedding plan for cache loss (20× multiplier at 95% hit ratio).
- Treating all miss spikes as stampede and adding locks, when the cause is penetration by random IDs.

## Interview follow-ups

**Q: Negative caching risks?**

Newly created entities hidden until negative TTL expires — invalidate on creation or keep TTL short. Also cache only genuine not-found, not transient DB errors.

**Q: When is a Bloom filter worth it?**

Large keyspaces with heavy non-existent-key traffic (enumeration, typos, stale links). ~10 bits/key for 1% false positives; plan rebuild/update strategy for new keys.

**Q: How do you survive total cache loss?**

Admission control toward DB, degraded/static responses, circuit breakers, gradual rewarming with traffic ramping. Decide degraded behaviour before the incident.

**Q: Jitter range for TTLs?**

±10–20% typically spreads mass expiry enough without materially changing staleness budgets. Larger jitter for bulk-warmed sets.

**Q: Which metrics separate the three failures?**

Miss rate by key cardinality, empty-result rate, hot-key miss concurrency, and correlation with cache node events or expiry alignment.

## Deep dive — derivations, edge cases and decision rules

The three failures differ in which term of the miss equation explodes. Origin load is $L = \lambda(1-h)$ for request rate $\lambda$ and hit ratio $h$, but penetration adds a term that no hit ratio on real keys can reduce: requests for keys that cannot exist contribute $\lambda_{bogus}$ directly to the origin, so effective load is $\lambda_{real}(1-h) + \lambda_{bogus}(1-b)$, where $b$ is the fraction rejected by a Bloom guard or negative cache. Breakdown is a transient in $h$ for one key: $h$ falls to zero for that key for one regeneration interval, and duplicated regeneration multiplies the cost. Avalanche is a correlated fall in $h$ across the keyspace, either because expiry times were synchronised at write time or because the cache tier itself failed, in which case $h \to 0$ everywhere and origin load multiplies by $1/(1-h_{steady})$. Jitter works because it convolves a delta-function expiry distribution with a uniform spread, flattening peak miss rate roughly in proportion to the jitter width.

$$L_{origin} = \lambda_{real}(1-h) + \lambda_{bogus}(1-b), \qquad \text{avalanche multiplier} = \frac{1}{1-h_{steady}}$$

Hypothetical second example: a ticketing API serves 60,000 reads/s at $h = 0.97$, so the database sees 1,800 queries/s and is provisioned for 6,000. Sensitivity analysis separates the threats. Penetration: an enumerator adding 8,000 bogus seat-map requests/s overwhelms the database even though real-key caching is healthy; a Bloom guard rejecting 99% cuts that to 80/s. Breakdown: one final-match key at 12,000 reads/s expiring with 100 ms regeneration creates about 1,200 duplicate queries in a burst — painful but brief if coalesced. Avalanche: losing the cache tier sends all 60,000 reads/s to a 6,000-query/s database, a 33-fold jump over steady miss load, which no database tuning survives; only admission control shedding to a degraded seat map, plus gradual rewarming, keeps the service up. The same dashboard symptom — database CPU at 100% — thus demands three different first actions, and applying the wrong one wastes the incident.

Edge cases blur the taxonomy. A deploy that flushes local caches while also warming shared keys with identical TTLs manufactures an avalanche one TTL later, long after the deploy is forgotten. Negative caching a key that is then created converts penetration defence into a correctness bug unless creation invalidates the sentinel. Bloom guards built from a stale snapshot reject newly created entities, which looks like penetration in reverse. Partial cache-tier failure is subtler than total loss: consistent hashing remaps only the dead node's keys, so miss rate rises by roughly that node's share, but if the surviving nodes then saturate and evict, the failure cascades node by node. Retry storms amplify all three: clients retrying timed-out bogus or hot-key requests multiply $\lambda$ precisely when $h$ is lowest, so retry budgets and jittered backoff are part of cache defence, not an afterthought.

Decision rules: instrument miss rate split by empty-result rate, distinct-key cardinality and top-key concentration before choosing a fix; empty results above about 20% of misses indicate penetration, one key above 10% of misses indicates breakdown, and a fleet-wide step change indicates avalanche. Size origin protection for the multiplier, not the steady state: if $1/(1-h)$ exceeds the database's headroom factor, admission control and a degraded response are mandatory, not optional. Jitter TTLs by at least $\pm 10\%$, and $\pm 25\%$ or more for bulk-warmed sets. Cap negative-cache TTL at 60–300 s with invalidation on create. Rehearse total cache loss quarterly; if the database cannot survive 60 s at $h = 0$ with shedding enabled, the design, not the incident response, is what needs fixing.

### Sources

- [Redis documentation](https://redis.io/docs/latest/)
- [RFC 9111: HTTP Caching](https://datatracker.ietf.org/doc/html/rfc9111)

## Cheat sheet

- Penetration: non-existent keys → negative cache + Bloom filter + validation.
- Breakdown: hot-key expiry → coalescing/SWR/early refresh.
- Avalanche: mass expiry/cache loss → jitter, HA, shedding, warming.
- Cache loss multiplier = 1/(1−hit ratio); size DB protection accordingly.
- Diagnose by signature before applying fixes; they do not substitute.

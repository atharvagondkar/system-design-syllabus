---
title: TTL strategy and staleness budgets
group: 4 · Caching
order: 69
---

# TTL strategy and staleness budgets

## Definition

A TTL (time to live) strategy assigns each cached entry a lifetime after which it is considered stale and must be refreshed or revalidated; a staleness budget is the product-level statement of how old data may be when served, from which TTLs at each cache layer are derived. TTLs are the safety net under every invalidation scheme: even if explicit invalidation fails, staleness is bounded. Choosing TTLs balances origin load and hit ratio against freshness, per data type, rather than one global default.

## Intuition

TTL is the expiry date on milk: it does not guarantee the milk is fresh before that date if it was left in the sun, but it bounds how wrong things can get and forces regular replacement. A staleness budget is deciding, per food, what risk you accept — minutes for sushi, months for rice. Systems get in trouble when one expiry rule is applied to everything, or when nobody can state the budget a TTL was derived from.

## Diagram

```text
Staleness budget (e.g. 120s) split across layers:
  Browser TTL 30s + CDN TTL 60s/SWR + Redis TTL 30s <= budget
Short TTL: fresher, more origin load (keys/TTL = refresh rate).
Long TTL: cheaper, staler; jitter TTLs to avoid synchronised expiry.
```

## How it works / Formal theory

The load maths: for a key read at rate r with TTL T and coalescing, origin fetches are about 1/T per key regardless of r, so lengthening TTL from 60 s to 600 s cuts refresh load 10× while multiplying worst-case staleness 10×. Across many keys, aggregate origin refresh load ≈ number_of_cached_keys / average_TTL. Hit ratio for a key read as a Poisson process at rate r is roughly 1 − 1/(rT) for rT >> 1: keys read less often than their TTL mostly miss, so caching cold keys with short TTLs wastes memory. This drives per-class TTLs: hot reference data minutes–hours, catalogue data tens of seconds–minutes, personalised data seconds or none, negative entries seconds–a minute.

Layer composition: staleness budgets must be allocated across browser, CDN, local, and distributed layers, since worst-case age adds. Techniques to soften TTL cliffs: stale-while-revalidate (serve stale briefly while refreshing), stale-if-error (availability during origin failure), TTL jitter (±10–20%) to desynchronise mass expiry, and refresh-ahead for hot keys. Validation-based freshness (ETag/If-Modified-Since) lets long TTLs coexist with correctness for HTTP caches: revalidation is a cheap 304 instead of a full refetch, though it still costs a round-trip.

Setting TTLs by data type requires product input: prices and inventory (seconds, or revalidate at checkout), profile/display data (minutes), feature flags (seconds, with push for kill switches), static assets (immutable, hashed URLs, a year), search results (tens of seconds), permissions (near-zero — security data should not be stale-cached; if cached, seconds with explicit invalidation on change). Document the budget next to the TTL in code/config so future engineers know what promise they are keeping.

```text
origin_refresh_load ≈ cached_keys / avg_TTL   (with coalescing)
hit_ratio(key) ≈ 1 - 1/(read_rate x TTL) for read_rate x TTL >> 1
worst_staleness = sum of layer TTLs (+ SWR windows)
```

```text
Staleness budget 120s ─▶ CDN TTL 60 + SWR 30, Redis TTL 30 ─▶ worst ≈ 120s
TTL jitter: T x (1 ± 0.15) prevents synchronised expiry
```

## Worked example

Hypothetical: an e-commerce catalogue caches 2 million product entries in Redis. At TTL 60 s, refresh load is about 33,000 origin fetches/s if all keys stay warm — more than the product DB can serve — but in practice only 200,000 keys are read within any minute, so effective refresh load is ~3,300/s. Raising TTL to 600 s for long-tail products and keeping 60 s for the top 10,000 sellers cuts refresh load roughly 5× while keeping price staleness for important products within a minute; checkout always revalidates price and stock synchronously, so catalogue staleness is a display issue, not a correctness one. The tiered TTL policy comes directly from the budget conversation: display staleness 10 minutes acceptable, transactional staleness zero.

## Comparisons & trade-offs

| Data type | Typical TTL | Rationale | Extra mechanism |
|---|---|---|---|
| Immutable static assets | 1 year | Hashed URL versions content | Cache-busting filenames |
| Catalogue/display content | 60–600 s | Display staleness acceptable | SWR, tag purge on change |
| Prices/inventory display | 10–60 s | Near-real-time expectation | Revalidate at checkout |
| Sessions | Minutes–hours sliding | Activity-based expiry | Explicit logout invalidation |
| Feature flags/config | 5–60 s | Fast propagation | Pub/sub push for kill switches |
| Permissions/security | 0–few s | Revocation must bite | Explicit invalidation, no shared cache |
| Negative entries | 5–60 s | Stop penetration, allow creation | Invalidate on create |

## Failure modes & traps

- One global TTL for all data, simultaneously too stale for prices and too short for reference data.
- TTL without jitter after bulk warming, causing synchronised expiry and origin stampedes.
- Forgetting layer composition: 60 s at CDN plus 60 s at Redis plus 60 s local is a 3-minute budget nobody approved.
- Caching permissions or balances with comfortable TTLs and discovering revocation takes minutes.
- Short TTLs on cold keys that are read less often than TTL, wasting cache memory for near-zero hit ratio.

## Interview follow-ups

**Q: How do you pick a TTL from a staleness budget?**

Allocate the budget across layers, subtract SWR windows, and set TTLs so worst-case age fits. Then check origin refresh load (keys/TTL) is sustainable; if not, add layers, coalescing, or renegotiate the budget.

**Q: Long TTL with purge, or short TTL?**

Long TTL + reliable purge gives best hit ratio and freshness when changes are known events. Short TTL is the safety net when purge paths are unreliable. Mature systems use both.

**Q: Why jitter TTLs?**

Keys written together (deploys, warming, bulk imports) otherwise expire together, creating stampedes. ±10–20% jitter spreads refresh load at negligible staleness cost.

**Q: What TTL for negative caching?**

Long enough to stop penetration storms (tens of seconds), short enough that newly created entities appear quickly — or invalidate the negative entry on creation and use minutes.

**Q: How do sliding vs absolute expiry differ for sessions?**

Sliding extends on activity (user convenience, unbounded session if active); absolute caps total lifetime (security). Combine: sliding idle timeout plus absolute maximum.

## Cheat sheet

- TTL bounds staleness even when invalidation fails; derive from product budget.
- Refresh load ≈ keys/TTL; hit ratio needs read_rate × TTL >> 1.
- Allocate budget across layers; worst staleness adds up.
- Jitter TTLs, add SWR/stale-if-error to soften cliffs.
- Security/transactional data: near-zero TTL or synchronous revalidation.

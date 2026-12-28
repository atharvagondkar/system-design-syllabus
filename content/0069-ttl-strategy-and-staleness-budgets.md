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

## Deep dive — derivations, edge cases and decision rules

TTL selection is an optimisation with two measurable curves. Freshness cost grows with TTL: if the underlying value changes as a Poisson process at rate $u$ per key, a cached copy of age $a$ is stale with probability $1 - e^{-ua}$, and averaging age uniformly over $[0, T]$ gives stale-read probability approximately $uT/2$ for $uT \ll 1$. Origin cost falls with TTL: refresh load per warm key is $1/T$, so aggregate load is $K/T$ for $K$ warm keys. Total cost $C(T) = \alpha \cdot uT/2 + \beta \cdot K/T$, with $\alpha$ the cost of stale reads weighted by read rate and $\beta$ the cost per origin fetch, is minimised at $T^* = \sqrt{2\beta K / (\alpha u)}$, the square-root shape explaining why TTLs are forgiving near the optimum and why order-of-magnitude errors, not $20\%$ tweaks, are what hurt. Staleness budgets enter as constraints rather than costs for data where staleness is a correctness or safety issue: there $T$ is capped by budget regardless of the optimum, and origin load must be absorbed by layers, coalescing, or purge-based freshness instead.

$$
P(\text{stale read}) \approx \frac{uT}{2}, \qquad C(T) = \alpha \frac{uT}{2} + \beta \frac{K}{T}, \qquad T^* = \sqrt{\frac{2\beta K}{\alpha u}}
$$

Hypothetical sensitivity example, distinct from the e-commerce catalogue above: a transit app caches departure boards for $K = 30{,}000$ stations. Departures change effectively at $u = 1/180$ per second for busy stations. At $T = 60$ s, stale-read probability is about $60/(2 \times 180) \approx 17\%$, meaning one in six riders sees a board missing the latest change, while refresh load is $30000/60 = 500$ fetches/s if all stations stay warm. At $T = 15$ s, staleness falls to about $4\%$ but refresh load quadruples to $2{,}000$/s. Sensitivity by station class resolves the tension: the top $500$ stations take $80\%$ of reads and get $T = 10$ s with refresh-ahead, costing $50$ fetches/s; the remaining $29{,}500$ get $T = 300$ s, costing about $98$ fetches/s, with higher staleness where readership and change rate are both low. Total origin load near $150$/s beats either uniform policy on both axes, illustrating that per-class TTLs dominate any single global value.

Edge cases: TTLs interact with clock behaviour; expiry computed from wall clocks across machines with skew can extend or shorten effective TTL, so monotonic clocks should govern local expiry. Sliding expiration can keep a session or entry alive indefinitely under steady reads, defeating absolute freshness caps unless both are configured. Stale-while-revalidate and stale-if-error windows extend worst-case age beyond nominal TTL and must be counted inside the budget, not treated as free. Negative TTLs that are too long delay visibility of newly created entities, which users experience as lost writes. Finally, TTL is not a substitute for invalidation where a specific change is known and consequential, such as a revoked permission or a corrected price; it is the backstop when invalidation is missed.

Decision rules: derive each TTL from a written staleness budget and check $K/T$ refresh load against origin capacity, keeping it below $30\%$ of sustainable origin read rate. Tier TTLs by read rate and change rate: hot, fast-changing keys get short TTL plus refresh-ahead or purge; cold keys get long TTL or no caching when $rT < 1$. Jitter all bulk-set TTLs by $\pm 10$--$20\%$. Count SWR and stale-if-error windows inside the budget, with stale-if-error capped at a stated multiple such as $5T$. Permissions, balances, and inventory-at-checkout get TTL near zero or synchronous revalidation regardless of load maths. Review TTLs when read mix shifts: alarm if refresh load or stale-read complaints move $25\%$ from baseline.

### Sources

- [RFC 9111: HTTP Caching](https://datatracker.ietf.org/doc/html/rfc9111)
- [Redis EXPIRE command](https://redis.io/docs/latest/commands/expire/)

## Cheat sheet

- TTL bounds staleness even when invalidation fails; derive from product budget.
- Refresh load ≈ keys/TTL; hit ratio needs read_rate × TTL >> 1.
- Allocate budget across layers; worst staleness adds up.
- Jitter TTLs, add SWR/stale-if-error to soften cliffs.
- Security/transactional data: near-zero TTL or synchronous revalidation.

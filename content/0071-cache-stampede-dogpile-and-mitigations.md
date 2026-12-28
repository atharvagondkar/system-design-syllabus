---
title: Cache stampede / dogpile and mitigations
group: 4 · Caching
order: 71
---

# Cache stampede / dogpile and mitigations

## Definition

A cache stampede (dogpile) occurs when a popular cached entry expires or is evicted and many concurrent requests miss simultaneously, all querying the backend for the same data and overwhelming it — potentially causing timeouts that prevent the cache from ever repopulating, sustaining the outage. Mitigations include request coalescing/single-flight, locking with stale serving, stale-while-revalidate, probabilistic early refresh, and TTL jitter. It is the cache-specific form of the thundering herd, focused on hot keys.

## Intuition

A single door into a shop with a queue outside: when the 'closed' sign flips, everyone pushes through at once and jams the doorway, so nobody gets in — including the person who would reopen the shop properly. The backend query that would repopulate the cache is that person. Stampede protection ensures one request does the repopulation work while others wait briefly or use the slightly stale copy already in hand.

## Diagram

```text
Hot key TTL expires
  Req1 --miss--> DB fetch (slow) --+
  Req2 --miss--> DB fetch ---------+--> DB stampede
  ReqN --miss--> DB fetch ---------+
Fix: lock/coalesce to 1 fetch, serve stale meanwhile, TTL jitter,
     refresh-ahead before expiry, probabilistic early refresh.
```

## How it works / Formal theory

The arithmetic is brutal for hot keys: a key read 20,000 times/s whose regeneration query takes 200 ms will, on expiry without protection, launch up to 20,000 × 0.2 = 4,000 concurrent identical queries before the first completes — enough to saturate a database shard, slow the regeneration query itself, and cascade. Locking approaches (only lock holder regenerates, others wait or serve stale) must handle lock-holder death with lock TTLs, and waiters need timeouts with stale fallback. Single-flight coalescing achieves the same within a process; across instances, per-instance coalescing plus an origin shield or distributed lock bounds total regeneration concurrency.

Probabilistic early expiration (PER algorithm) refreshes before expiry with probability increasing as expiry nears and scaled by regeneration cost: a request recomputes early if now − delta × beta × ln(random) ≥ expiry, where delta is regeneration time. This spreads refreshes and makes stampede probability negligible for hot keys at the cost of occasional early regeneration. Stale-while-revalidate is the HTTP-native equivalent: serve stale, one background revalidation. Both require tolerating bounded staleness, which is usually the right trade for hot display data.

Prevention also includes not creating stampede conditions: jitter TTLs set in bulk, warm caches before traffic shifts, avoid flushing entire caches in production (flushall is an outage button), and set eviction policies so hot keys are not evicted under memory pressure in the first place. Detection: origin query rate spikes correlated with key expiry, cache miss rate alarms per hot key, and regeneration concurrency metrics.

```text
concurrent_regenerations ≈ read_rate x regeneration_time (unprotected)
PER: refresh early if now - delta*beta*ln(rand) >= expiry_time
protected: 1 regeneration per key per instance (or globally via shield/lock)
```

```text
Hot key expires ─▶ 4,000 concurrent DB queries (stampede) vs 1 leader + waiters/stale
SWR/PER: refresh before/at expiry in background; readers never block
```

## Worked example

Hypothetical: a celebrity profile cache entry is read 15,000 times/s, TTL 60 s, regeneration joins three tables taking 150 ms. Unprotected expiry launches roughly 15,000 × 0.15 = 2,250 concurrent identical joins; DB CPU saturates, join latency rises to 3 s, application threads pile up waiting, and the entry cannot repopulate because every regeneration attempt times out — a 60-second TTL has created a multi-minute outage. With single-flight per instance (40 instances) plus stale-while-revalidate, regeneration concurrency is at most 40, readers serve the stale profile for under a second, and DB load for the key is negligible. Adding PER-style early refresh makes even the stale window rare.

## Comparisons & trade-offs

| Mitigation | Mechanism | Staleness | Scope | Risk |
|---|---|---|---|---|
| Single-flight/coalescing | Leader regenerates, waiters share | None (waiters wait) | Per instance | Waiter timeout handling |
| Lock + serve stale | Holder refreshes, others stale | Bounded stale | Distributed via lock | Lock holder death, TTL needed |
| Stale-while-revalidate | Background refresh on expiry | SWR window | CDN/app layer | Budget must allow staleness |
| Probabilistic early refresh | Refresh before expiry randomly | Minimal | Per instance | Extra regenerations |
| TTL jitter + warming | Desynchronise expiry | None | Fleet | Does not protect single hot key alone |

## Failure modes & traps

- Hot keys with expensive regeneration and no coalescing — the exact stampede recipe.
- Lock-based regeneration where waiters block with no timeout or stale fallback, converting stampede into queueing collapse.
- Flushing caches (flushall, full redeploy with cold local caches) into full production traffic.
- Identical TTLs across hot keys set during warming, synchronising multiple stampedes.
- Eviction pressure removing hot keys, creating stampedes unrelated to TTL expiry.

## Interview follow-ups

**Q: Single-flight or distributed lock?**

Single-flight per instance is simpler and usually enough (origin sees instance-count regenerations). Distributed locks/shields cut it to one globally but add lock failure modes.

**Q: How does probabilistic early refresh work?**

Each read may trigger regeneration before expiry with probability rising as expiry approaches, scaled by regeneration cost, so some request refreshes early and expiry never finds a cold key.

**Q: What should waiters do during regeneration?**

Serve stale if available; else wait with a short timeout then regenerate independently or fail fast. Never wait unboundedly behind one leader.

**Q: How do you test stampede protection?**

Load-test hot-key expiry: prime the key, let it expire under load, and measure origin concurrency and p99. Also test cache-flush and cold-start scenarios.

**Q: Does a longer TTL fix stampedes?**

It makes them rarer, not smaller, and increases staleness. Coalescing/SWR fix the mechanism; TTL choice remains a freshness decision.

## Deep dive — derivations, edge cases and decision rules

A stampede is a queueing instability, not merely duplicated work. Let a hot key receive $\lambda$ reads per second and let regeneration take $D$ seconds when the origin is unloaded. During one regeneration, $\lambda D$ further requests arrive; if each starts its own regeneration, origin concurrency jumps to about $\lambda D$ and, by Little's law, the effective service time stretches as those queries contend for CPU, buffer cache and connection slots. That stretch admits still more duplicates, so the fixed point can vanish: regeneration latency grows faster than completions drain it, timeouts discard finished work, and the cache never refills. Probabilistic early refresh (PER) attacks the trigger rather than the queue. Each reader independently decides to recompute before expiry with a hazard that rises as the deadline approaches, scaled by measured regeneration cost $\delta$ and a tuning factor $\beta$. The probability that no reader refreshes in the final window shrinks exponentially in the number of readers, which is why PER suits very hot keys and does little for keys read once a minute.

$$P(\text{no early refresh}) \approx \exp\left(-\int_{t_0}^{T} \lambda \, p(t)\, dt\right), \qquad \text{refresh if } t - \delta\beta\ln(u) \ge T,\ u\sim U(0,1)$$

Hypothetical second example, deliberately different from a celebrity profile: a currency-conversion table is read 900 times/s, regeneration calls a pricing service taking 80 ms, and 25 application instances each coalesce locally. Unprotected, expiry admits roughly $900 \times 0.08 = 72$ concurrent calls — survivable. Sensitivity matters more than that point estimate. If the pricing service degrades to 800 ms during the same expiry, concurrency becomes 720 and its own latency triples under load, pushing toward the unstable regime. With per-instance single-flight, worst-case concurrency is capped at 25 regardless of $D$; with stale-while-revalidate (SWR) plus one global refresher, it is capped at 1 and readers pay no latency at all, at the price of serving rates up to the SWR window old. If $\lambda$ were only 20/s, by contrast, even the degraded case yields 16 duplicates, and elaborate distributed locking would cost more failure modes than it removes.

Edge cases cluster around the protector itself. A distributed lock whose holder dies mid-regeneration blocks refresh until lock expiry, so lock TTL must exceed p99 regeneration time yet stay short enough to recover; fencing tokens prevent a paused holder writing an older value after a successor. Waiters that block unboundedly convert origin overload into thread-pool exhaustion, so waiter timeouts should be a small multiple of normal regeneration time, after which serving stale or failing fast beats queueing. Negative results and errors must not be cached as if they were the value, or one origin blip becomes a TTL-long outage. Clock skew across instances distorts PER and expiry arithmetic. Finally, coalescing keyed only by cache key is wrong when the value depends on tenant, locale or authorisation scope: coalesced waiters must share the exact variant, or one tenant receives another's payload.

Decision rules follow from the product $\lambda D$, estimated per hot key from metrics rather than guessed. If $\lambda D < 5$, plain cache-aside is fine. Between roughly 5 and 50, per-instance single-flight plus short waiter timeouts suffice. Above 50, or when regeneration touches a scarce origin, require SWR or PER so readers never wait on regeneration, and cap global regeneration concurrency with a semaphore per key class. Set $\beta = 1$ as the PER default and raise it only when regeneration is expensive relative to TTL; if $\delta$ exceeds about 5% of TTL, refresh-ahead is usually cheaper than expiry handling. Alert when regeneration concurrency per key exceeds instance count, since that signals coalescing has broken, and load-test expiry at twice peak $\lambda$ with origin latency artificially inflated tenfold.

### Sources

- [RFC 9111: HTTP Caching](https://datatracker.ietf.org/doc/html/rfc9111)
- [Redis documentation](https://redis.io/docs/latest/)

## Cheat sheet

- Stampede load ≈ read rate × regeneration time concurrent duplicates.
- Coalesce regeneration; waiters serve stale or wait briefly.
- SWR and probabilistic early refresh remove the expiry cliff.
- Jitter TTLs, warm caches, never flush into live traffic.
- Protect hot keys from eviction as well as expiry.

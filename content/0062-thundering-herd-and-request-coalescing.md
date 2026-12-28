---
title: Thundering herd and request coalescing
group: 3 · Load balancing & traffic
order: 62
---

# Thundering herd and request coalescing

## Definition

A thundering herd is a synchronised surge of requests triggered by a shared event: a cache entry expiring, a service restarting, a cron boundary, a popular item dropping, or thousands of clients retrying at the same instant. Request coalescing (also called request collapsing or single-flight) is the primary defence at cache/origin boundaries: concurrent identical requests are merged so one executes against the backend and all waiters share its result, converting a herd of N into load of 1.

## Intuition

When a stadium gate opens, everyone surges at once; when a cache key expires, every waiting request misses simultaneously and stampedes the database for the same row. The herd is rarely caused by total traffic volume — average load may be trivial — but by synchronisation: independent actors aligned by a shared clock, TTL, or failure. Defences therefore attack synchronisation itself: jitter the triggers, coalesce the duplicates, and serve stale while one request refreshes.

## Diagram

```text
Hot key expires --> 10k requests miss at once --> Origin (crushed)
Fix: request coalescing / lock: 1 fetcher, 9,999 wait or serve stale
     + TTL jitter so keys do not expire together
     + stale-while-revalidate refreshes before expiry
```

## How it works / Formal theory

Coalescing mechanics: the first request for a key becomes the leader and executes; subsequent identical requests attach as waiters to the leader's in-flight result (Go's singleflight, CDN request collapsing, cache-lock patterns). Waiters need timeouts — if the leader hangs, waiters must not hang forever; typically they wait a bounded time then either serve stale or execute independently. Coalescing works per instance naturally; across a fleet, each instance coalesces its own herd, so origin load becomes fleet-size rather than client-count, and an origin shield coalesces again to near one. Key correctness matters: coalesce only truly identical requests (same cache key, same authorisation scope), never merge personalised responses across users.

Desynchronisation is the complementary defence: jitter TTLs so keys set together do not expire together (TTL ± 10–20% random), jitter retry backoffs, jitter cron schedules and client polling intervals, and stagger cache warming. Probabilistic early refresh (refresh a hot key before expiry with probability increasing as expiry approaches) spreads refresh load. Serving stale-while-revalidate means expiry never blocks readers at all: one background refresh, everyone else serves the slightly stale copy.

Capacity view: a hot key requested 50,000 times/s with a 60 s TTL generates, without coalescing, a burst of up to 50,000 origin requests in the second after expiry if all readers miss — enough to saturate a database shard. With coalescing plus SWR, origin sees about one fetch per TTL window. Herds also occur without caches: service restart causing connection storms to a database (mitigate with connection-pool ramp-up and jittered reconnect), and synchronised client polling (add jitter and use push/long-poll where appropriate).

```text
herd_size_without_coalescing ≈ request_rate x miss_window
with coalescing: origin_load ≈ instances (or ~1 behind a shield)
jittered TTL = TTL x (1 ± random(0.1-0.2)) desynchronises expiry
```

```text
50k readers ─▶ cache key expires ─▶ 1 leader fetches origin, 49,999 wait/serve stale
without coalescing: 50k simultaneous origin fetches for the same row
```

## Worked example

Hypothetical: a homepage configuration object is read 30,000 times/s from cache with a 300 s TTL, set identically on all edge nodes during a deploy. At expiry, each of 40 app instances sees a flood of misses; without coalescing they issue thousands of concurrent identical queries, database CPU spikes to 100%, query latency rises from 5 ms to 2 s, and timeouts cascade into the homepage itself — a self-inflicted outage every 5 minutes. With per-instance single-flight plus stale-while-revalidate, exactly one query per instance refreshes the object while readers serve the stale copy; origin load for the object becomes 40 queries per 5 minutes. Adding ±15% TTL jitter prevents the next synchronised expiry across instances.

## Comparisons & trade-offs

| Defence | Attacks | Mechanism | Limit |
|---|---|---|---|
| Request coalescing/single-flight | Duplicate concurrent misses | Leader executes, waiters share | Per-instance unless shielded |
| Stale-while-revalidate | Expiry blocking readers | Serve stale, refresh async | Bounded staleness required |
| TTL/schedule jitter | Synchronised triggers | Randomise expiry/poll times | Does not reduce total load |
| Probabilistic early refresh | Expiry cliff | Refresh before TTL with rising probability | Extra refreshes for cold keys |
| Connection ramp/jitter | Restart storms | Stagger reconnects, pool warm-up | Slower recovery to full capacity |

## Failure modes & traps

- Identical TTLs set in bulk during deploys or cache warming, guaranteeing synchronised expiry herds.
- Coalescing waiters with no timeout, so one hung leader stalls every waiter behind it.
- Merging requests across authorisation scopes, leaking one user's response to coalesced waiters.
- Retry storms after an outage with no jitter — the herd that keeps a recovering service down.
- Polling clients on fixed intervals aligned to wall-clock boundaries, creating minute-boundary spikes.

## Interview follow-ups

**Q: Coalescing or stale-while-revalidate?**

Both: SWR means readers never block on expiry, coalescing ensures the background refresh itself is singular. Together origin load per hot key approaches one fetch per TTL window.

**Q: How do you coalesce across a fleet, not just per instance?**

An origin shield/mid-tier cache coalesces fleet-wide; alternatively a distributed lock per key (with care for lock-holder failure). Per-instance coalescing already cuts load by the herd-per-instance factor.

**Q: What timeout should coalesced waiters have?**

A fraction of the request deadline; on timeout serve stale if available or execute independently. Waiters must never be worse off than uncoalesced requests by much.

**Q: Where else do herds hide?**

Cron jobs at midnight, certificate/token refresh at fixed expiry, connection re-establishment after failover, and cache warming after deploys. Jitter every synchronised trigger.

**Q: How do you detect herd risk before an incident?**

Look for hot keys with aligned TTLs, graph origin request rate at fine granularity around expiry boundaries, and load-test cache-cold scenarios, not just steady state.

## Deep dive — derivations, edge cases and decision rules

Treat expiry as a renewal process. A hot key read at rate $r$ with TTL $T$ and no coalescing generates origin fetches only in the miss window $w$ between expiry and repopulation; the expected herd size is approximately $r \cdot w$, and $w$ itself grows under load because origin latency rises with concurrent fetches. That positive feedback is the mathematical core of a stampede: if origin latency $L(n)$ increases with concurrency $n$, then $w \approx L(n)$ and $n \approx r \cdot L(n)$, which can have no stable fixed point once $r \cdot L'(n) > 1$. Coalescing breaks the loop by fixing $n = 1$ per coalescing domain regardless of $r$. Probabilistic early refresh attacks it differently: refresh with probability increasing as remaining TTL shrinks, for example when $-\beta \cdot \delta \cdot \ln(\text{random}) $ exceeds time-to-expiry, where $\delta$ is recompute time and $\beta$ tunes earliness, so the expected refresh happens before expiry and the miss window rarely opens. Jitter spreads $M$ keys expiring together over a window $J$, cutting peak refresh rate from roughly $M/w$ to $M/J$.

$$
n_{herd} \approx r \cdot L(n_{herd}), \qquad \text{stable only if } r \cdot L'(n) < 1; \qquad \text{peak refresh} \approx \frac{M}{J}
$$

Hypothetical sensitivity example, unlike the homepage object above: a live-sports score key is read $r = 8{,}000$ times/s, recompute takes $120$ ms unloaded, and TTL is $10$ s. Uncoalesced, the first miss window admits about $8000 \times 0.12 = 960$ concurrent recomputes; if each recompute scans a table and origin CPU saturates, latency stretches to $2$ s, admitting $16{,}000$ waiters-turned-fetchers, a textbook runaway. Per-instance coalescing across $25$ instances caps origin concurrency at $25$, keeping latency near $150$ ms. Sensitivity to TTL: shortening TTL to $2$ s for fresher scores raises steady refresh rate only from $0.1$/s to $0.5$/s per key with coalescing, trivial, but multiplies stampede opportunities fivefold without it. Sensitivity to jitter: $400{,}000$ match keys warmed at kickoff with identical $60$ s TTLs would refresh within one miss window; $\pm 20\%$ jitter spreads them over $24$ s, so peak refresh falls to about $400000/24 \approx 16{,}700$/s, still large, which argues for jitter plus a refresh rate limiter rather than jitter alone.

Failure analysis: leader failure is the sharp edge. If the single-flight leader crashes or its origin call hangs, waiters need a timeout strictly below their own deadline, after which exactly a bounded few should retry as new leaders, not all of them, or the herd re-forms at the timeout instant; randomised waiter timeouts desynchronise that second herd. Coalescing across authorisation scopes or A/B variants leaks or corrupts responses, so the coalescing key must include every dimension that changes the payload. Negative results coalesce too, but caching a coalesced error for the full TTL converts a transient origin blip into a sustained outage for that key. Clock-based triggers beyond caches, such as token refresh at fixed expiry across a fleet, produce identical mathematics with $r$ equal to fleet size.

Decision rules: enable coalescing for any key whose $r \cdot L$ could exceed $20$ concurrent origin fetches, i.e. whenever read rate times recompute latency is non-trivial. Set waiter timeout to at most half the request deadline and jitter it by $\pm 25\%$. Jitter every bulk-set TTL by at least $\pm 10\%$, and $\pm 20\%$ when more than $10{,}000$ keys are warmed together. Serve stale for up to a stated bound, such as $30$ s for scores or $5$ minutes for configuration, while one refresh proceeds; beyond that bound fail rather than silently serve ancient data. Alarm on origin concurrency per key and on refresh rate, not only on total origin QPS, because herds are per-key events. Load-test the cold-cache and mass-expiry case at $2\times$ expected peak before launch.

### Sources

- [RFC 5861: HTTP Cache-Control extensions for stale content](https://www.rfc-editor.org/rfc/rfc5861)
- [Go singleflight package](https://pkg.go.dev/golang.org/x/sync/singleflight)

## Cheat sheet

- Herds are synchronisation failures, not volume failures.
- Coalescing: one leader executes, waiters share — origin load ~instances or ~1.
- SWR + jittered TTLs remove the expiry cliff entirely.
- Waiter timeouts and authorisation-scoped keys are mandatory.
- Jitter retries, polls, crons, reconnects — every shared trigger.

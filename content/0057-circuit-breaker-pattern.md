---
title: Circuit breaker pattern
group: 3 · Load balancing & traffic
order: 57
---

# Circuit breaker pattern

## Definition

A circuit breaker wraps calls to a dependency and tracks failures; when the failure rate crosses a threshold over a rolling window, the breaker opens and subsequent calls fail fast (or return a fallback) without touching the dependency, for a cooldown period. After the cooldown it enters half-open, allowing a small probe volume; success closes it, failure reopens it. Named for the electrical device, it prevents a sick dependency from consuming caller threads, connections, and latency budget, and gives the dependency room to recover instead of being hammered by retries.

## Intuition

When a fuse blows at home, the circuit is cut instantly rather than letting wires heat until something melts; you fix the fault, then reset. Software breakers do the same for call graphs: a dependency timing out at 5 s per call will otherwise fill every caller's thread pool with waiting threads, turning one service's outage into a fleet-wide cascade. Failing fast in microseconds preserves caller capacity for work that can still succeed, and the half-open probe is the cautious test of whether the fault has cleared.

## Diagram

```text
Caller --> Circuit breaker --> Dependency
             CLOSED: calls pass, count errors/slow calls
             OPEN:   fail fast / fallback, no calls for cooldown
             HALF-OPEN: probe few calls; success closes, failure reopens
```

## How it works / Formal theory

Mechanics: the breaker maintains counts over a sliding window (e.g., last 20 calls or last 10 s, with a minimum volume before tripping so 2 failures out of 2 early calls do not open it). Trip conditions combine error percentage (commonly 50%) and slow-call percentage (calls exceeding a duration threshold count as failures even if they eventually succeed, because latency is the resource being protected). Libraries such as Resilience4j, Polly, and Envoy's outlier detection implement variants; Envoy ejects individual hosts rather than breaking the whole dependency, which composes with load balancing.

Fallback design is where breakers earn or lose their value. Options: return cached/stale data, return a degraded default (empty recommendations), queue the work for later, or fail the request fast with a clear error. The right choice is per-dependency and product-aware: a recommendations breaker opening should never fail checkout; a payments breaker opening should fail checkout fast rather than queue charges ambiguously. Breakers also interact with retries: retrying through an open breaker is pointless, and retries should count toward breaker statistics or they mask failure rates. Timeouts must be shorter than breaker slow-call thresholds to be coherent.

Recovery dynamics need care. Half-open probes should be few and representative; if the dependency recovered only partially (one of five instances healthy), probes may succeed and close the breaker into a still-sick pool — host-level ejection handles this better. Cooldown should back off on repeated reopening. Metrics and alerts on breaker state transitions are essential observability: an open breaker is a symptom, and dashboards should show which dependency, since when, and what fallback users are receiving.

```text
trip if failures/window >= 50% AND volume >= min_calls (e.g. 20)
closed --trip--> open (fail fast, cooldown T) --probe--> half-open --ok--> closed
protected capacity: threads freed = arrival_rate x (timeout - fail_fast_time)
```

```text
Caller ─▶ [Breaker: closed] ─▶ Dependency        failures 12/20 ─▶ OPEN: fail fast + fallback
                                          cooldown 30s ─▶ half-open probe ─▶ close or reopen
```

## Worked example

Hypothetical: a checkout service calls a fraud-scoring dependency at 2,000 requests/s with a 2 s timeout and 200 threads dedicated to it. The dependency degrades to hanging until timeout. Without a breaker, throughput through that pool collapses to 200/2 = 100 requests/s, queues build, and checkout p99 exceeds 10 s even though the rest of checkout is healthy. With a breaker tripping at 50% failures over 20 calls, within a second calls fail fast in under 1 ms and checkout falls back to a rules-based score; thread pool utilisation drops to near zero, checkout p99 returns to 400 ms with slightly worse fraud decisions, and the dependency receives only occasional half-open probes instead of 2,000 requests/s of retry-amplified load while it recovers.

## Comparisons & trade-offs

| State | Behaviour | Exit condition | User impact |
|---|---|---|---|
| Closed | Calls pass, stats recorded | Failure/slow rate over threshold | Normal |
| Open | Fail fast or fallback, no calls | Cooldown expires | Degraded but fast |
| Half-open | Limited probe calls | Probe success/failure | Testing recovery |
| (Host ejection) | Sick hosts removed from LB pool | Ejection timeout, success probe | Capacity reduced, quality kept |

## Failure modes & traps

- Breaker thresholds with no minimum volume, opening on the first two failures after a deploy and flapping thereafter.
- Fallbacks that return plausible-but-wrong data (zero balance, empty permissions) instead of an honest degraded state.
- Counting only exceptions, not slow calls, so a dependency hanging just under timeout never trips the breaker while eating all threads.
- Retries wrapping the breaker so each logical request makes multiple attempts against an open breaker, defeating fail-fast.
- One breaker for all dependencies or all tenants, so one sick integration degrades unrelated features.

## Interview follow-ups

**Q: Circuit breaker vs retries — how do they compose?**

Retries handle transient blips inside the breaker; the breaker stops retries when failure is sustained. Order: breaker outside, limited retries with backoff inside, total budget bounded by deadline.

**Q: How do you set trip thresholds?**

From dependency SLOs: error rate clearly above normal (e.g. 50% over ≥20 calls in 10 s) plus slow-call threshold near the timeout. Tune with game days; too sensitive flaps, too lax protects nothing.

**Q: What fallback for a payments dependency?**

Fail fast with a clear, retryable error and preserve the order in a pending state. Never fabricate a payment result. For non-critical enrichments, stale/default fallbacks are appropriate.

**Q: Breaker per dependency or per host?**

Per dependency protects callers; per-host ejection (Envoy outlier detection) preserves capacity when one instance is sick. Mature setups use both layers.

**Q: How do you avoid half-open thundering herd?**

Allow only a few probe calls, ideally one at a time per instance, with jittered cooldowns so many callers do not probe simultaneously.

## Cheat sheet

- Closed → open on failure/slow rate over window with minimum volume; half-open probes recovery.
- Fail-fast frees threads: protected capacity = rate × (timeout − fail-fast).
- Fallback is a product decision per dependency; never fabricate critical results.
- Count slow calls as failures; compose retries inside the breaker.
- Alert on breaker state; open is a symptom pointing at the dependency.

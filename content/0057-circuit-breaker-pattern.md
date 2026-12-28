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

## Deep dive — derivations, edge cases and decision rules

### Mechanism and capacity derivation

A breaker is a statistical detector, and its tuning is a detection-latency versus false-trip trade. Suppose the breaker evaluates the last $W$ calls (or a time window containing about $W$ calls at the current rate) and trips when the failure fraction exceeds threshold $\theta$, with a minimum volume $W_{\min}$. If a dependency fails completely, detection takes roughly the time to accumulate enough failing calls to cross $\theta$ — at call rate $\lambda$, on the order of $\theta W / \lambda$ seconds if the window was previously healthy — during which the caller still pays full timeout cost per call. The capacity protected once open follows Little's law: threads (or connections, or in-flight slots) that would be held for the timeout duration $T_{\text{out}}$ are instead held for the fail-fast duration $T_{\text{ff}}$, freeing approximately

$$
\lambda \times (T_{\text{out}} - T_{\text{ff}})
$$

concurrent slots — the difference between a caller that collapses and one that merely degrades. False trips are governed by binomial noise: if the healthy failure rate is $p_0$, the observed fraction over $W$ calls has standard deviation about $\sqrt{p_0(1-p_0)/W}$, so $\theta$ must sit several standard deviations above $p_0$ or normal variance opens the breaker. Small windows detect fast but trip spuriously; large windows are stable but slow, and at low call rates a count-based window may take minutes to fill, which is why time-based windows with minimum volume are preferred for low-traffic dependencies. Slow-call detection adds a second statistic — fraction of calls exceeding a duration threshold — because a dependency that always succeeds in 4 s is as destructive to caller capacity as one that fails, via the same Little's-law term with $T_{\text{out}}$ replaced by its actual latency.

Half-open probing is a sampling problem: admitting $k$ probe calls and closing on success risks closing into a partially recovered dependency (say one of five instances healthy, so probes succeed with probability $1/5$ each and $k$ probes may still pass by luck or by load-balancer preference). Host-level ejection and success-rate-based outlier detection handle partial failure better than a single global breaker state.

### Second worked example (hypothetical sensitivity analysis)

Hypothetical: a dependency is called at $\lambda = 3$ requests/s from one instance, with a breaker window of 20 calls, minimum volume 20, threshold 50%. After a total failure begins, accumulating 20 calls takes about 6.7 s, and roughly half the window must turn over before the fraction crosses 50% — detection in the 4–7 s range, during which each call waits out a 2 s timeout. The same settings at $\lambda = 2{,}000$/s detect in well under a second. Sensitivity to threshold: with a healthy baseline failure rate $p_0 = 5\%$ and $W = 20$, the standard deviation of the observed fraction is about $\sqrt{0.05 \times 0.95 / 20} \approx 4.9\%$, so a 50% threshold is over nine standard deviations away — false trips are essentially impossible, but a dependency degraded to 30% failures (still terrible) never trips it. Lowering $\theta$ to 25% catches that degradation while remaining about four standard deviations above baseline. The lesson is that $\theta$ should be set from measured baseline plus a multiple of window noise, not copied from a library default, and low-rate dependencies need either smaller windows, time-based windows, or aggregation across caller instances to detect in reasonable time.

### Edge cases and failure analysis

Per-instance breakers multiply probes: with $N$ caller instances each half-opening independently, a recovering dependency receives $N \times k$ probes at once, which can knock it over again — jittered cooldowns and small $k$ are the mitigation. Breakers that count only exceptions miss latency-based degradation; breakers whose slow-call threshold exceeds the call timeout never see slow calls at all because timeouts fire first — thresholds must be ordered coherently. Finally, an open breaker suppresses the very traffic that would signal recovery, so probe traffic must be representative — same endpoint mix and payload sizes — or it will certify a dependency that still fails real requests.

### Decision rules and thresholds

- Set $\theta$ from measured baseline failure rate plus at least 3–4 window standard deviations; revisit after traffic or baseline changes.
- Choose window type by rate: count-based for high-rate dependencies, time-based with minimum volume for low-rate ones, targeting detection within a few seconds.
- Order timeouts coherently: slow-call threshold below call timeout, call timeout inside caller deadline.
- Jitter cooldowns, keep half-open probes few, and back off cooldown on repeated reopening.
- Alert on breaker open duration and fallback rate; a breaker open for an hour is an incident, not a steady state.

### Sources

- [Resilience4j: CircuitBreaker](https://resilience4j.readme.io/docs/circuitbreaker)
- [Martin Fowler: CircuitBreaker](https://martinfowler.com/bliki/CircuitBreaker.html)

## Cheat sheet

- Closed → open on failure/slow rate over window with minimum volume; half-open probes recovery.
- Fail-fast frees threads: protected capacity = rate × (timeout − fail-fast).
- Fallback is a product decision per dependency; never fabricate critical results.
- Count slow calls as failures; compose retries inside the breaker.
- Alert on breaker state; open is a symptom pointing at the dependency.

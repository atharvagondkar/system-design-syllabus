---
title: Graceful degradation and feature shedding
group: 10 · Reliability & SRE
order: 200
---
# Graceful degradation and feature shedding

## Definition

Graceful degradation is the deliberate reduction of functionality, freshness, or quality under overload or partial failure so that core user journeys keep working. Feature shedding is its mechanism: pre-planned tiers of features are disabled in priority order — recommendations, personalisation, live counters, rich media — freeing CPU, database, and dependency capacity for the essential path. The alternative is binary failure, where a system that could have served a simpler page serves an error instead. Degradation is therefore a design-time decision about what matters least, made calmly before an incident forces it chaotically.

## Intuition

A restaurant with a failing kitchen does not close; it stops serving the dishes that take longest and keeps the staples moving. Software needs the same menu engineering: know which features are garnish and which are the meal. The trap is that garnish is often wired into the main path — the homepage cannot render until the recommendations service answers — so degradation has to be architected with timeouts, fallbacks, and flags, not improvised by killing services during an outage and hoping.

## Diagram

```
[Load / p99 trigger] --> [Shed tiers in order]
  personalisation -> recommendations -> counters -> rich media
[Core path: checkout/auth] stays up on cached/static fallbacks
```

## How it works / Formal theory

Start by classifying features by user value per unit of scarce resource: checkout and login are protected; search suggestions, activity feeds, and 'people also viewed' are sheddable. Each sheddable feature gets a fallback — cached or static content, a simpler algorithm, an omitted module, stale data with a timestamp — and a switch: feature flag, config value, or automatic trigger from load signals such as queue depth, p99 latency, or error-budget burn rate.

```
shed order: personalisation → recommendations → live counters → rich media → search facets
trigger: utilisation > 80% or p99 > 2× SLO threshold sustained 2 min
fallback cost must be ~0: static/cached, no dependency call
```

Admission control complements shedding: reject or queue low-priority requests early (batch jobs, crawlers, free-tier API calls) with 429/503 and Retry-After, preserving capacity for interactive traffic. Load shedding at the edge is cheaper than shedding deep in the stack after resources are spent. Timeouts and circuit breakers convert a slow dependency into a fast fallback, because a dependency that answers in 10 seconds is worse than one that fails in 50 ms — it holds threads and connections hostage.

Degraded modes must be tested and visible: dashboards show which tier is active, alerts fire on entering degradation (it is a symptom), and recovery is gradual — re-enable features in reverse order with hysteresis so the system does not oscillate between modes. Product and support need pre-agreed language for what users see, because a silently stale price or missing feature generates tickets if it looks like a bug rather than a chosen trade-off.

## Worked example

Hypothetical: an e-commerce homepage normally calls 14 services; during a sale spike, traffic triples and the recommendations service saturates its database. With shedding tiers, at 80% fleet utilisation the system disables personalised recommendations (replaced by cached bestsellers), then live stock counters (replaced by 5-minute-old values), then review snippets. Each tier frees measurable capacity: recommendations alone were 25% of homepage database load. Checkout, search, and product pages — the revenue path — keep p99 under 400 ms. Without shedding, thread pools fill waiting on recommendations, the whole homepage times out, and the sale converts a traffic triumph into an outage.

## Comparisons & trade-offs

| Option | Strengths | Costs / when it loses |
|---|---|---|
| Feature flags, manual shedding | Human judgement, predictable, easy to communicate | Slow at 3 a.m.; depends on runbook and who is awake |
| Automatic load-triggered shedding | Reacts in seconds, consistent thresholds | Oscillation risk; triggers must be tuned and hysteresis added |
| Static/cached fallbacks | Near-zero marginal cost; always available | Staleness must be acceptable and labelled where it matters |
| Request prioritisation/admission control | Protects interactive traffic from batch and bots | Requires classifying traffic honestly; rejected clients may retry |

## Failure modes & traps

- Fallbacks that call the same failing dependency, so 'degraded mode' adds load instead of removing it.
- Shedding tiers defined in a wiki but never wired to flags, discovered during an incident to be unimplementable under pressure.
- No hysteresis on automatic triggers, flapping features on and off and confusing users, caches, and on-call alike.
- Degrading correctness-critical data — prices, balances, availability at checkout — where stale values create financial or legal harm.
- Timeouts so long that slow dependencies exhaust thread pools before any shedding trigger fires.
- Entering degraded mode silently with no dashboard or alert, masking an underlying failure for days.

## Interview follow-ups

**Q1. How do you decide what to shed first?** Rank features by user value per unit of scarce resource with product input in advance; garnish that costs database load goes before core journeys.

**Q2. Manual or automatic shedding?** Automatic for speed with tuned triggers and hysteresis, manual override for judgement; both need tested fallbacks and visible state.

**Q3. How does this differ from circuit breakers?** Breakers isolate a failing dependency per call site; shedding is a system-level policy reducing total work to protect core paths. They compose.

**Q4. What must a fallback never do?** Depend on the resource being protected, or present stale correctness-critical data as current.

## Cheat sheet

- Pre-rank features by value per scarce resource; shed garnish, protect core journeys.
- Fallbacks must be ~free: static, cached, or omitted — never another dependency call.
- Triggers: utilisation, queue depth, p99, burn rate; add hysteresis against flapping.
- Admission control sheds low-priority traffic early at the edge.
- Degraded mode is a symptom: dashboard it, alert on it, recover gradually.

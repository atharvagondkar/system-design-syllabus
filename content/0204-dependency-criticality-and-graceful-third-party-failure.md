---
title: Dependency criticality and graceful third-party failure
group: 10 · Reliability & SRE
order: 204
---
# Dependency criticality and graceful third-party failure

## Definition

Dependency criticality analysis classifies every external system a service relies on — databases, payment providers, auth, maps, email, third-party APIs — by what happens to user journeys when it fails, slows, or returns wrong data. Graceful third-party failure means designing so a dependency's outage degrades the product proportionally rather than totally: core journeys survive on fallbacks, queues, or cached data while dependent features pause. The premise is that dependencies fail on their schedule, not yours, and their SLO is a ceiling on yours unless the architecture decouples you from it.

## Intuition

Your availability is the product of your dependencies' availabilities along any synchronous path: five 99.9% dependencies in series give roughly 99.5%, before your own code fails at all. The design question for each dependency is therefore not 'is it reliable?' but 'what do users experience during its worst hour?' If the honest answer is 'our homepage errors because the recommendations vendor is down', the vendor has been promoted, accidentally, to a core system.

## Diagram

```
[Your service] --sync call--> [Third-party dependency]
      |  timeout budget, cache, fallback, alternate provider
      +-- composite availability = product of dependencies
```

## How it works / Formal theory

Map dependencies per user journey and tier them: critical (checkout cannot complete without payments), important (search works without personalisation), optional (social sharing widgets). For each, define failure behaviour: timeout budget, circuit breaker, fallback (cache, static, queued retry, alternate provider), and user-visible messaging. Synchronous calls are the risk multiplier; converting to asynchronous patterns — accept the order, queue the email, reconcile the payment webhook later — removes dependencies from the user's critical path entirely.

```
composite_availability = Π dependency_availability (series path)
5 × 99.9% ≈ 99.5%  →  ~3.6 h/month down from dependencies alone
timeout budget: Σ dependency timeouts < user-facing deadline
```

Third-party specifics compound the risk: rate limits and quotas that throttle you during your peak, API version deprecations, regional outages, credential expiry, and their retry guidance conflicting with yours. Contracts and status pages help but are not architecture. Multi-provider strategies (two payment processors, two SMS vendors) buy independence at integration and reconciliation cost, and only help if failover between them is tested — an untested alternate is a second dependency, not redundancy.

Observability must attribute failure: dashboards and alerts per dependency showing latency, error rate, and breaker state, so an incident's first question — us or them? — is answered in seconds. Error budgets should be partitioned mentally by dependency so a vendor's bad month visibly spends your budget and informs renewal or replacement decisions.

## Worked example

Hypothetical: a booking platform calls payments (99.95%), maps (99.9%), email (99.9%), and a reviews widget (99.5%) synchronously while rendering confirmation. Series availability is about 99.25% — over five hours of monthly failure sourced outside the platform. Redesign: payment stays synchronous with a second processor as tested fallback; maps fall back to a static image and address text; email moves to a queue with retry; reviews load asynchronously and vanish silently on failure. Confirmation-page availability now tracks the payment path alone, near 99.95%, and a reviews-vendor outage becomes invisible. Nothing about the vendors improved; the architecture stopped amplifying them.

Vendor management is part of the architecture: contractual SLOs with credits, status-page and incident-notification commitments, data-export and exit provisions, and periodic reviews of measured dependency performance against promises. Concentration risk deserves explicit mapping — five 'independent' dependencies may share one cloud region or one identity provider, so their failures correlate exactly when independence was the plan. Game days should include dependency failure injection, because fallback paths that have never carried production load are conjectures, however elegant the diagram looks.

## Comparisons & trade-offs

| Option | Strengths | Costs / when it loses |
|---|---|---|
| Synchronous call, no fallback | Simplest integration; fresh data | Dependency outage = your outage; latency adds in series |
| Cache/static fallback | Survives vendor outage; fast | Staleness; cache must be warmed and invalidated sanely |
| Async queue + retry | Removes dependency from user path; absorbs outages | Eventual consistency; users need 'pending' states; dedupe required |
| Multi-provider failover | Independence from single vendor failure | Double integration/reconciliation; failover must be drilled |

## Failure modes & traps

- Optional widgets and analytics beacons on the critical rendering path, able to hang or error the core page.
- No timeout on a third-party call, so their slowness exhausts your thread pools — their incident becomes your cascade.
- Assuming a vendor's 99.99% marketing number applies to your region, tier, and usage pattern without measuring it yourself.
- Alternate provider integrated but never failed over to, discovered broken during the primary's outage.
- Retries against a rate-limited vendor without backoff, converting throttling into a ban or a bigger bill.
- Credentials, certificates, or quotas for a dependency expiring unmonitored, causing a self-inflicted 'third-party' outage.

## Interview follow-ups

**Q1. How do you tier dependencies?** By user-journey impact when they fail: critical blocks the journey, important degrades it, optional should be invisible when gone.

**Q2. Why does series availability matter?** Availabilities multiply along synchronous paths, so several good dependencies compose into a mediocre system unless fallbacks or async patterns break the chain.

**Q3. When is multi-provider worth it?** For critical dependencies where outage cost exceeds duplicate integration and reconciliation, and only with tested failover.

**Q4. What do you monitor per dependency?** Latency percentiles, error rate, timeout and breaker state, quota headroom, and credential/cert expiry.

## Deep dive — derivations, edge cases and decision rules

Dependency analysis starts with series and parallel availability, then asks what breaks the multiplication. For synchronous dependencies with availabilities $a_i$, journey availability is at most $\prod a_i$; adding a fallback that succeeds with probability $f$ when the primary fails changes that dependency's effective availability to $a + (1-a)f$, which is why a mediocre fallback is so powerful: with $a=0.999$ and $f=0.9$, effective availability becomes 0.9999, buying a nine. Latency composes the same way: sequential calls add their distributions, so p99 of the sum is not the sum of p99s but grows with each hop, while parallel calls take the maximum, making the slowest of many dependencies the latency setter. Timeout allocation follows: given user deadline $T$, each dependency gets a slice, and slices must sum below $T$ with margin for retries, or the deadline is fiction. Quota is a hidden dependency: if a vendor allows $Q$ requests per minute and your peak needs more, effective availability at peak is capped at $Q/\lambda$ regardless of their uptime.

$$
A_{journey} \le \prod_i a_i, \qquad
a_{eff} = a + (1-a)f, \qquad
\sum_i timeout_i + margin \le T, \qquad
A_{peak} \le \frac{Q}{\lambda_{peak}}
$$

Correlation defeats naive multiplication in both directions: dependencies sharing a cloud region, identity provider, or DNS fail together, so parallel redundancy across them buys less than $1-(1-a)^2$ suggests, while series estimates assuming independence may understate joint outage probability. Mapping shared substrates is therefore part of criticality analysis, not an afterthought. Wrong-data failures break the model entirely: a dependency returning stale prices with 200 OK has perfect availability and negative value, so correctness checks, sanity bounds, and reconciliation belong in the fallback design.

**Second hypothetical example.** Hypothetical: a travel checkout depends synchronously on payments at 99.95%, fraud screening at 99.9%, and currency conversion at 99.9%, giving series availability about $0.9995 \times 0.999 \times 0.999 \approx 99.75\%$, roughly 108 minutes of failure per month. Caching exchange rates with a fallback succeeding 95% of the time lifts conversion's effective availability to $0.999 + 0.001 \times 0.95 = 0.99995$, and journey availability to about 99.845%. Making fraud screening asynchronous for low-risk orders, with post-hoc review, removes it from the series product for most traffic, approaching the payment-only 99.95%. Sensitivity: if payment availability halves its error rate improvement in reverse — dropping to 99.9% — it becomes the binding constraint and no fallback elsewhere recovers the journey; investment must go to a second processor. If fallback success $f$ drops to 0.5 because the cache is cold during the vendor's outage, the conversion gain halves, showing fallback readiness, not existence, is the variable.

More edge cases: dependency deprecation deadlines arriving during your peak season; sandbox environments that behave unlike production, hiding rate-limit behaviour; webhook-based integrations where the vendor's retry storm after your outage floods you on recovery; data-residency or licensing terms that forbid the obvious alternate provider; and credentials rotating on the vendor's schedule, not yours. Observability can mislead when vendor status pages lag reality, so measure from your own traffic. Exit costs deserve the same analysis as entry: data export formats, historical records, and customer-facing identifiers issued by the vendor determine whether switching is a project or a hostage negotiation.

Decision rules: if a dependency is optional for the journey, then load it asynchronously with silent failure, because series multiplication is self-inflicted. If a fallback exists, then test it under load regularly, because $f$ decays when unexercised. If one dependency's availability caps the journey below target, then invest there first — second provider, queue, or cache — because improving others cannot lift the product. If vendor quota is below your peak need, then negotiate, cache, or shed before launch, because peak availability is capped arithmetically. If two supposedly independent providers share a substrate, then discount the redundancy, because correlated failure removes the parallel gain.

### Sources

- [Microsoft Azure circuit breaker pattern](https://learn.microsoft.com/en-us/azure/architecture/patterns/circuit-breaker)
- [Amazon Builders Library: avoiding fallback in distributed systems](https://aws.amazon.com/builders-library/avoiding-fallback-in-distributed-systems/)

## Cheat sheet

- Series availability multiplies: 5 × 99.9% ≈ 99.5%.
- Tier dependencies per journey: critical / important / optional.
- Timeout + breaker + fallback for every synchronous third-party call.
- Async queues remove dependencies from the user critical path.
- Untested alternate provider is a second dependency, not redundancy.

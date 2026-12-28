---
title: Deployment strategies: canary, blue-green, feature flags
group: 10 · Reliability & SRE
order: 211
---
# Deployment strategies: canary, blue-green, feature flags

## Definition

Deployment strategies control how new code reaches production and how quickly it can be withdrawn. Canary releases expose a small fraction of traffic or users to the new version and expand on healthy signals; blue-green keeps two full environments and switches traffic atomically; feature flags decouple deployment from release, toggling behaviour at runtime for chosen cohorts. All three exist because the riskiest moment in a system's life is change itself, and the goal is to make change small, observable, and reversible rather than rare and terrifying.

## Intuition

Deploying to everyone at once is betting the company on your test suite; canarying is placing a small bet, watching the result, then sizing up. The deeper shift is separating three events that older processes fused: code arriving on servers, users seeing new behaviour, and old code being removed. Feature flags and progressive rollout let each happen on its own schedule, so a bad feature is switched off in seconds without a redeploy, and a good deploy can sit dark until product is ready.

## Diagram

```
[Release] --> [Canary 1% -> 5% -> 25% -> 100%] --metric gates--> [Promote]
                    | regression                    [Blue-green: swap]
                    +--> [Auto-rollback]            [Flags: runtime dial]
```

## How it works / Formal theory

Canary analysis compares canary vs baseline on error rate, latency percentiles, and business metrics over a bake period, with automated rollback on regression. Traffic fraction steps (1% → 5% → 25% → 100%) balance detection speed against exposure; cell or AZ-based canaries align blast radius with architecture. Blue-green suits stateful or hard-to-canary systems: green is provisioned, smoke-tested, traffic switches via load balancer or DNS, blue remains as instant rollback — at double environment cost and with database schema compatibility as the hard constraint, since both versions may touch shared data.

```
canary: 1% → 5% → 25% → 100%, bake + metric gates at each step
rollback triggers: error rate, p99, saturation, business KPI deltas
schema rule: expand → migrate → contract (old and new code coexist)
```

Feature flags add runtime control: percentage rollouts, cohort targeting, kill switches for risky features, and experimentation. Flag debt is the tax — stale flags multiply code paths and test matrices — so flags need owners, expiry dates, and cleanup automation. Database changes follow expand-contract: add new columns/tables compatibly, backfill, switch reads, then remove old structures in a later release, ensuring any rollback still finds a schema it understands.

Progressive delivery unifies these: automated pipelines promoting through stages gated by SLO burn and synthetic checks, with human approval only where judgement adds value. Deploy frequency then becomes a safety feature — small changes, often, each cheap to reverse.

## Worked example

Hypothetical: a pricing-service change passes tests but doubles database queries per request under production data shapes. Canaried at 1% of traffic, its p99 rises from 180 ms to 420 ms and database CPU on its shard climbs; automated analysis halts promotion and rolls back within 8 minutes, affecting a sliver of requests with slower responses and no errors. The same change deployed fleet-wide would have saturated the database at peak and cascaded. A feature flag around the new pricing path would have allowed an even faster kill — seconds, no redeploy — which is why the team pairs canaries for code with flags for behaviour.

Rollback speed deserves the same engineering as rollout speed: one-command or automated reversal, database compatibility verified, and feature-flag kill switches tested in game days rather than assumed. Deployment metrics — frequency, lead time, change failure rate, time to restore — the DORA set, tell whether progressive delivery is actually reducing risk or merely adding ceremony. A rising change failure rate with canaries in place usually indicts metric gates or canary representativeness, not the concept, and should trigger gate tuning before process abandonment.

## Comparisons & trade-offs

| Option | Strengths | Costs / when it loses |
|---|---|---|
| Canary release | Small blast radius, real-traffic validation, automated rollback | Needs metric gates and traffic splitting; slow full rollout |
| Blue-green | Atomic switch, instant rollback, pre-tested environment | Double environment cost; schema compatibility still required |
| Feature flags | Runtime kill switch, cohort targeting, decouple deploy/release | Flag debt, code-path multiplication, config-service dependency |
| Big-bang deploy | Simple, fast, one version everywhere | Full blast radius; rollback under pressure; change becomes feared |

## Failure modes & traps

- Canary without automated metric gates, relying on someone watching a dashboard at the right moment.
- Schema migration that breaks the old version, making rollback impossible exactly when it is needed.
- Feature flags never cleaned up, until behaviour depends on an archaeology of toggles nobody dares remove.
- Canary cohort unrepresentative — internal users or one region — missing the data shape that triggers the bug.
- Blue-green switch with connection draining ignored, dropping in-flight requests and long-lived connections.
- Flag service as a hard dependency with no cached fallback, so its outage changes product behaviour globally.

## Interview follow-ups

**Q1. Canary or blue-green?** Canary for stateless services with good metrics and traffic splitting; blue-green when atomic switch or pre-warming matters and double cost is acceptable.

**Q2. Why decouple deploy from release?** Code can ship dark, be validated in production, and be exposed by cohort with a seconds-fast kill switch independent of redeploys.

**Q3. How do database changes stay rollback-safe?** Expand-contract: backward-compatible schema first, backfill, switch, contract later; old and new code must both run at every step.

**Q4. What gates promotion automatically?** Error rate, latency percentiles, saturation, and business KPIs versus baseline, with bake time at each step.

## Deep dive — derivations, edge cases and decision rules

Canary sizing is a statistics problem before it is a deployment problem. To detect an error-rate regression from baseline $p_0$ to $p_1$ with reasonable confidence, the canary needs enough requests that the standard error $\sqrt{p(1-p)/n}$ is small against $p_1-p_0$. Detecting a doubling from 0.1% to 0.2% errors requires on the order of tens of thousands of canary requests; at 1% of a 2,000 rps service, that is 20 rps and roughly half an hour of bake. Smaller services must choose between longer bakes, larger canary fractions, or accepting that only gross regressions are detectable — there is no fourth option. Exposure cost scales as fraction times duration times severity, while detection power scales with total canary requests, so for a fixed request budget, a larger fraction for a shorter time detects equally fast but exposes more users per minute if the bug is severe; a smaller fraction for longer exposes fewer users but delays the release and risks time-of-day confounding. Feature flags change the geometry: kill-switch latency is config propagation time, seconds rather than redeploy minutes, but each flag doubles the behaviour space, and $k$ interacting flags imply up to $2^k$ combinations, almost none of which are tested.

$$n \gtrsim \frac{z^2\,p(1-p)}{(p_1-p_0)^2}, \qquad Exposure \approx f \times T_{bake} \times severity$$

Blue-green removes partial-exposure statistics by switching all traffic at once, which is why its safety depends entirely on pre-switch verification and instant switch-back, and why database compatibility, not compute, is its binding constraint.

**Second example (hypothetical).** A search service at 10,000 rps canaries at 2%, giving 200 rps; baseline error rate is 0.05%, so expecting about 36 errors in a 30-minute bake, enough to spot a doubling with moderate confidence. Automated analysis halts at a statistically significant regression, and rollback completes in 3 minutes. Sensitivity: if traffic halves overnight to 5,000 rps, the same 2% canary needs twice the bake for equal power, so fixed-duration gates silently weaken at night — gate on request count, not minutes. If the canary fraction doubles to 4%, detection time halves but twice as many users see a severe bug before the halt; for a change touching payments, that trade is usually wrong, while for a cosmetic ranking tweak it is fine.

Edge cases beyond unrepresentative cohorts and flag debt: canary instances with cold caches showing latency regressions that are artefacts, causing false rollbacks until teams learn to ignore the gate; bugs triggered only by data shapes or tenant configurations absent from the canary slice; migrations where new code writes a format old code misreads, so rollback itself corrupts; flag evaluation defaults that differ between services, splitting behaviour during a config outage; and long-lived mobile clients that keep calling the old API for months, making server-side rollback only half the story. Canaries also miss slow-burn defects — memory leaks, gradual queue growth — whose signal needs hours, longer than any reasonable bake.

Decision rules: if baseline error rate is low and traffic is modest, then size the canary by required request count because percentage alone guarantees nothing statistically. If a change is behaviour-only and reversible in seconds, then put it behind a flag with a tested kill switch because flag rollback beats redeploy rollback. If schema change is involved, then use expand-contract migrations and verify old code against new schema before rollout, because rollback safety is decided there. If the canary cohort cannot represent production data shapes, then canary by cell or tenant segment rather than random requests, because representativeness beats randomness. If flags accumulate beyond a handful per service, then schedule flag removal as part of the release, because untested combinations grow exponentially.

### Sources
- [Google SRE Workbook — Canarying Releases](https://sre.google/workbook/canarying-releases/)
- [Kubernetes — Deployments](https://kubernetes.io/docs/concepts/workloads/controllers/deployment/)

## Cheat sheet

- Canary steps 1→5→25→100% with metric gates and auto-rollback.
- Blue-green: atomic switch, instant rollback, double cost, schema still shared.
- Flags decouple deploy from release; own them, expire them, clean them.
- Expand → migrate → contract for every schema change.
- Small frequent changes are safer than rare large ones.

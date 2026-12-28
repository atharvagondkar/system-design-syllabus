---
title: Feature flags and progressive delivery telemetry
group: 12 · Observability
order: 246
---
# Feature flags and progressive delivery telemetry

## Definition
Feature flags (feature toggles) decouple deployment from release: code ships dark, then is enabled for chosen users, percentages, or regions via runtime configuration, with instant rollback by flipping the flag. Progressive delivery extends this into a disciplined rollout process — canary releases, ring deployments, automated analysis of error/latency/business metrics at each step, and automatic halt/rollback on regression. Telemetry is what makes it safe: every flag evaluation and exposure must be observable, and metrics must be sliceable by flag state, or progressive delivery is just slow deployment with extra steps.

## Intuition
Big-bang releases bet the whole user base on staging fidelity. Flags turn release into a dial: 1% of users, watch golden signals, 10%, 50%, 100% — with the ability to turn the dial back in seconds without a redeploy. The cost is complexity: every flag doubles a code path, stale flags become archaeology, and flag state becomes part of the system's true configuration that incidents must account for.

## Diagram

```
[Flag service] --> [SDK cache in app] --> [Evaluate: 1% -> 10% -> 100%]
        | outage: last-known/default, never everything-on
        +--> [Telemetry per variant: errors, latency, KPI]
```

## How it works / Formal theory
**Flag types and lifecycle.** Release flags (short-lived, removed after rollout), experiment flags (A/B tests), ops/kill-switch flags (shed load, disable a failing integration), permission/entitlement flags (plan-based features — these are product config, not temporary). Each flag needs an owner, creation date, expiry/review date, and removal ticket; flag debt — hundreds of stale flags with interacting states — is a leading cause of 'works in staging' mysteries. Evaluation should be local and cached (SDK with streaming updates, e.g. LaunchDarkly/Unleash/Flagsmith-style or homegrown config service) so flag checks add microseconds, not a network call per request, with safe defaults if the flag service is unreachable.

**Targeting and consistency.** Percentage rollouts hash a stable key (user/tenant ID) so a user consistently sees one variant:

```
bucket = hash(flag_key + user_id) mod 10000
enabled if bucket < rollout_basis_points
```

Sticky bucketing prevents flickering experiences and makes experiment analysis valid. Target by tenant, region, plan, app version, or internal users first (dogfooding ring), then canary cohort, then general.

**Progressive delivery mechanics.** Automated rollout steps gated on analysis: compare canary vs baseline error ratio, p99 latency, saturation, and business KPIs over a bake window with statistical or threshold criteria; auto-halt and rollback on breach, page a human with the diff. This is the same machinery as canary deploys (Argo Rollouts/Flagger-style) applied to flag flips. Telemetry requirements: log flag exposures (who got which variant, when) for experiment analysis and incident forensics; emit metrics labelled by flag variant for key flags (watch cardinality — only for active rollouts); annotate dashboards with flag flips alongside deploys.

**Failure modes of the flag system itself.** Flag service outage must fail to last-known/default state, never to 'everything on'. A bad flag config can outage production as surely as bad code: treat flag changes as production changes — review, audit log, gradual application for high-blast-radius flags, and kill switches tested before they are needed.

## Worked example
Hypothetical: a new pricing engine ships behind a flag. Rollout: internal users 1 day, 1% of tenants for 4 hours (error ratio and checkout conversion compared against control; with 200,000 checkouts/day, 1% gives ~2,000 checkouts — enough to detect a gross error-rate regression, not a 0.1% conversion dip, so criteria are set accordingly), then 10%, 50%, 100% over three days with automated halt if error ratio exceeds baseline by 0.5 percentage points or p99 by 20%. At 10%, p99 rises 35% due to an uncached lookup; auto-halt holds at 10%, team adds caching, resumes. Total user impact: a latency bump for a tenth of tenants for two hours instead of a full outage and emergency rollback. Flag removed two weeks after 100%, with the old code path deleted in the same change.

## Comparisons & trade-offs
| Mechanism | Blast radius control | Rollback speed | Complexity | Best for |
|---|---|---|---|---|
| Big-bang deploy | None | Redeploy (minutes–hours) | Lowest | Low-risk, small systems |
| Canary deploy | % of instances/traffic | Shift traffic back | Medium | Infrastructure/runtime changes |
| Feature flag rollout | % of users/tenants, targeted | Seconds (flip) | Flag debt management | Product features, kill switches |
| Ring deployment | Internal→beta→GA cohorts | Halt promotion | Medium | Client apps, platforms |
| Blue-green | Whole-environment switch | Switch back | Double infra cost | Risky migrations, instant revert |

## Failure modes & traps
- **Flags without owners or expiry**, accumulating into untestable combinatorial state.
- **Flag evaluation via remote call per request**, adding latency and a hard dependency to every path.
- **Non-sticky percentage rollout**, users flickering between variants and experiments invalidated.
- **No exposure logging**, so nobody can tell who saw the broken variant during an incident.
- **Flag flips treated as harmless config** without review/audit — they are production changes.
- **Testing only flag-on state**; the off path (rollback state) must also work, including data written by the new path being readable by the old.
- **Kill switches never exercised**, discovered broken during the incident they exist for.

## Interview follow-ups
**Q: Flag or canary deploy?** A: Flags control user/tenant exposure independent of deployment and flip in seconds — best for product behaviour. Canaries control instance/traffic share — best for runtime/infrastructure changes. Mature teams use both, gated by the same metrics.

**Q: How do you prevent flag debt?** A: Owner and expiry on every flag, removal ticket created with the flag, dashboards of stale flags, and CI checks flagging flags past review date. Release flags should live weeks, not quarters.

**Q: What if the flag service goes down?** A: SDKs cache last-known state locally with safe defaults; evaluation never blocks requests. Defaults are chosen per flag — kill switches default to the safe state, release flags to off/last-known.

**Q: How do you analyse a rollout statistically?** A: Compare canary vs control on error ratio, latency percentiles, and business KPI over bake windows sized to traffic; predefine halt thresholds so decisions are not negotiated mid-incident.

**Q: Data compatibility during flag rollback?** A: New code must write data old code can read (expand-contract), or rollback breaks. Test both flag states against production-shaped data before rollout.

## Deep dive — derivations, edge cases and decision rules

**Exposure, detection, and the arithmetic of a rollout step.** A progressive rollout trades blast radius against detection speed, and both sides are quantifiable. If a flag is enabled for a fraction $q$ of $N$ daily users and the new path has a defect affecting a fraction $d$ of exposed sessions, expected affected users per day are $N q d$ — exposure grows linearly in $q$. Detection runs the other way: to distinguish an error-ratio increase from $p_0$ to $p_1$ in the exposed cohort, the required exposed sample is roughly $n \approx 16\, p_0(1-p_0)/(p_1-p_0)^2$ for conventional error rates, so the time to detect at cohort traffic $qN$ per day is

$$t_{\text{detect}} \approx \frac{16\, p_0(1-p_0)}{(p_1-p_0)^2 \, q N}$$

Doubling $q$ halves detection time but doubles exposure during that time; expected harm before detection, $N q d \cdot t_{\text{detect}}$, is roughly invariant in $q$ for defects detectable from the same metric. That invariance is the deep argument for small initial steps anyway: it holds only if monitoring actually fires and someone or something acts, and small steps bound the worst case when detection fails entirely. Bucketing quality also matters: hash-based assignment of $N$ users into basis points has binomial fluctuation $\sqrt{N q (1-q)}$, negligible at scale but visible for small tenant counts, where a 1% rollout of 200 tenants is two tenants, plus or minus one — a 50% relative swing in who is exposed.

**Second example (hypothetical).** A consumer app with 2 million daily users rolls out a new search ranking behind a flag. Baseline search error ratio is 0.3%. At $q = 0.5\%$, the cohort is 10,000 users/day; detecting a doubling of errors to 0.6% needs roughly $16 \times 0.003 / 0.003^2 \approx 5{,}300$ exposed sessions, under a day of cohort traffic. Sensitivity: start at $q = 0.05\%$ instead and detection stretches toward a week, during which a subtle defect sits unmeasured — small is not automatically safe. Jump straight to $q = 10\%$ and detection takes about an hour, but if the defect corrupts saved searches for 2% of exposed users, expected harm before the halt is on the order of thousands of users rather than dozens. If the randomisation unit switches from users to 5,000 enterprise tenants, a 1% step is 50 tenants and one whale tenant can dominate every metric; tenant rollouts need stratification by size, not just hashing.

**Edge cases beyond the usual list.** Flag interactions create untested combinations: two flags each safe alone can compose into a broken path, and pairwise testing grows quadratically. Propagation skew means different servers briefly hold different flag states, so a single user journey can straddle variants mid-checkout. Mobile clients may cache flag state for days, so flipping a kill switch does not reach the installed base that needs it. Missing evaluation attributes (no tenant ID on a background job) silently fall through to defaults, often the wrong variant. Irreversible data writes by the new path — a migrated schema, a sent email — make flag-off a partial rollback at best. Prerequisite flags chain failures: if flag A gates flag B, an A misconfiguration disables B's kill switch too.

**Decision rules.** If the defect you fear is detectable from error or latency telemetry, then size the first step from the detection formula, because exposure and detection time trade off predictably. If the feared defect is silent data corruption, then start far smaller and add reconciliation checks, because telemetry-based detection will not fire. If tenant sizes vary by orders of magnitude, then stratify or hand-pick early cohorts, because hash percentages misrepresent exposure. If a flag has been at 100% for more than a few weeks, then remove it and the old path, because the rollback option it preserves is worth less than the combinatorial state it adds.

### Sources
- [Martin Fowler: Feature Toggles](https://martinfowler.com/articles/feature-toggles.html)
- [Argo Rollouts documentation](https://argoproj.github.io/argo-rollouts/)

## Cheat sheet
- Decouple deploy from release; sticky bucketing `hash(flag+user) mod 10000 < rollout_bp`.
- Local cached evaluation, safe defaults, flag service outage ≠ outage.
- Progressive steps gated on error/latency/KPI comparison with auto-halt/rollback.
- Log exposures; annotate dashboards with flips; audit flag changes as prod changes.
- Owner + expiry + removal ticket per flag; test the off/rollback path and data compatibility.

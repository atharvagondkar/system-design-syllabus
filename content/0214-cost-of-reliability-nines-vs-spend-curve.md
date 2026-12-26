---
title: Cost of reliability: nines vs spend curve
group: 10 · Reliability & SRE
order: 214
---
# Cost of reliability: nines vs spend curve

## Definition

The cost of reliability describes how the expense of availability rises non-linearly with each additional nine: moving from 99% to 99.9% is routine engineering, 99.9% to 99.99% demands redundancy and automation, and 99.99% to 99.999% requires multi-region active-active, exhaustive testing, and organisational maturity — each nine typically costing several times the previous. The curve exists because remaining failure modes get rarer, more correlated, and more expensive to eliminate, while the user-visible benefit of each nine shrinks. Rational SLO setting finds the point where marginal reliability cost exceeds marginal user and business value.

## Intuition

The first nines remove common failures: crashes, single servers, bad deploys without rollback. Later nines hunt rare, correlated failures — regional outages, control-plane bugs, human error during incidents — each requiring architectural duplication to survive. Meanwhile users cannot perceive the difference between 99.95% and 99.99% if their own network and device fail more often than your service. Spending past the perception threshold buys dashboard pride, not user happiness, unless contracts or safety demand it.

## Diagram

```
99% ~7.3h/mo   99.9% ~43min   99.99% ~4.3min   99.999% ~26s
   cost per nine rises steeply: redundancy, automation, staffing
```

## How it works / Formal theory

Translate nines into allowed downtime to feel the steps: 99% permits ~7.3 hours/month, 99.9% ~43 minutes, 99.99% ~4.3 minutes, 99.999% ~26 seconds. Each step demands qualitatively different architecture. 99.9% is a well-run multi-AZ service with automated failover and disciplined deploys. 99.99% adds redundancy for every dependency, canary automation, chaos testing, and on-call maturity, because a single 10-minute incident blows two months of budget. 99.999% effectively requires multi-region active-active, cell isolation, formal change control, and accepting that human operations themselves are the dominant failure source.

```
downtime/month: 99% ≈ 7.3 h · 99.9% ≈ 43 min · 99.99% ≈ 4.3 min · 99.999% ≈ 26 s
cost drivers per nine: redundancy ×, automation, testing, staffing, velocity loss
value test: revenue/user-trust saved per avoided minute vs cost to avoid it
```

Costs hide beyond infrastructure: slower feature velocity from change controls, senior staffing for on-call, duplicated third-party contracts, and the opportunity cost of reliability work displacing product work. Composite availability caps ambition — promising 99.99% atop 99.9% dependencies requires redundancy around each, multiplying cost again. Tiering is the pragmatic answer: checkout and authentication at the highest tier, recommendations and analytics several nines lower, so spend concentrates where minutes convert to money or trust.

The decision framework is marginal analysis with error budgets: if the budget is never spent, the SLO may be stricter than needed and velocity is being taxed; if it is always exhausted, either invest or renegotiate the target honestly rather than normalising breach.

## Worked example

Hypothetical: a B2B platform at 99.9% loses roughly 43 minutes monthly; at an estimated $2,000/minute of churn risk and support cost, expected loss is ~$86k/month. Engineering estimates 99.99% requires multi-region active-active, a second payment provider, and two additional SREs — about $180k/month fully loaded — to save at most $77k/month of expected loss. The rational choice is targeted investment instead: fix the top two incident causes, tier the SLO so billing gets 99.95% while reporting stays 99.9%, and revisit when revenue per minute doubles. Reliability spend followed marginal value, not nines envy.

Reliability investment also buys option value that spreadsheets miss: enterprise customers demanding contractual SLOs, regulated workloads requiring audit evidence, and the recruiting signal of a team known for operational excellence. Conversely, reliability theatre — nines pursued for marketing while error budgets burn unexamined — destroys credibility with the engineers asked to fund it. The honest conversation presents the curve, the marginal costs, and the user impact of each step, then lets business ownership choose the point rather than engineering quietly defaulting to maximum.

## Comparisons & trade-offs

| Option | Strengths | Costs / when it loses |
|---|---|---|
| 99% → 99.9% | Backups, monitoring, basic redundancy; large user-visible gain | Still ~43 min/month down; single incidents noticeable |
| 99.9% → 99.99% | Multi-AZ everything, automation, canaries, chaos testing | Cost multiplies; dependency SLOs bind; velocity taxed |
| 99.99% → 99.999% | Multi-region active-active, cells, formal change control | Extreme cost; human error dominates; users cannot perceive gain |
| Tiered SLOs by journey | Spend where minutes equal money; relax elsewhere | Requires honest journey classification and per-tier architecture |

## Failure modes & traps

- Copying a hyperscaler's five-nines marketing as your SLO without their budget, staffing, or user base.
- Uniform SLO across all features, over-engineering analytics while checkout shares the same target.
- Ignoring composite availability: promising nines that dependencies make mathematically unreachable.
- Counting only infrastructure cost while velocity loss and on-call staffing dominate the real bill.
- Never spending the error budget, signalling an over-strict SLO taxing delivery for imperceptible gain.
- Chasing the next nine while repeat incidents from known causes remain unfixed — the cheapest reliability is removing known failure modes.

## Interview follow-ups

**Q1. Why does each nine cost multiples more?** Remaining failures are rarer and more correlated, requiring architectural duplication, automation, and organisational maturity rather than component fixes.

**Q2. How do you justify an SLO financially?** Expected loss per downtime minute versus marginal cost of the next nine, tiered by user journey.

**Q3. What caps achievable availability?** Dependency availability along synchronous paths, unless redundancy or degradation breaks the series composition.

**Q4. When is a lower SLO the right answer?** When users cannot perceive the difference, budget is never spent, and reliability spend displaces higher-value product work.

## Cheat sheet

- Downtime/month: 99.9% ≈ 43 min, 99.99% ≈ 4.3 min, 99.999% ≈ 26 s.
- Each nine costs multiples: redundancy, automation, staffing, velocity.
- Tier SLOs by journey; spend where minutes convert to money/trust.
- Composite dependency availability caps your promise.
- Unspent error budget may mean the SLO is taxing velocity needlessly.

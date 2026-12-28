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

## Deep dive — derivations, edge cases and decision rules

The nines curve is convex because each nine removes a class of failure, and the remaining classes are progressively rarer and more expensive to engineer away. Allowed downtime per month is $(1-a)\times 43{,}200$ minutes for availability $a$: 43.2 minutes at 99.9%, 4.32 at 99.99%, 0.432 at 99.999%. Composite availability multiplies across serial dependencies, so a service depending on five components at 99.95% each cannot exceed about 99.75% no matter how good its own code is — the dependency budget must be allocated before the target is promised. The economic optimum sits where marginal cost of the next nine equals marginal expected loss avoided: if downtime costs $c$ per minute and an investment $\Delta C$ per month buys $\Delta D$ fewer expected downtime minutes, it pays when $c\,\Delta D>\Delta C$. Expected loss should use the distribution, not just the mean, because a single four-hour outage can trigger contractual penalties and churn that forty six-minute outages do not; risk aversion rationally pushes spend above the mean-based optimum for tail-heavy loss. Error budgets convert the target into a release policy: budget remaining is permission to ship, budget exhausted is a freeze, which prices reliability in the currency teams actually spend — velocity.

$$D_{allowed}=(1-a)\times 43{,}200\ \text{min/month}, \qquad A_{composite}=\prod_i a_i, \qquad \text{Invest if } c\,\Delta D>\Delta C$$

Note that measured availability depends on the SLI definition: request-based SLIs weight busy minutes more, time-based SLIs weight 3 a.m. equally with peak, and the choice changes which incidents matter.

**Second example (hypothetical).** A marketplace estimates downtime cost at \$4,000/minute in lost commission and credits. Moving checkout from 99.9% to 99.95% halves allowed downtime from 43.2 to 21.6 minutes, worth at most about \$86,000/month if the budget were fully consumed, and realistically half that in expected terms. The programme to get there — second payment provider, cell isolation for checkout, extra on-call — costs \$55,000/month, so it is marginal and depends on how much of the current budget incidents actually burn. Sensitivity: if transaction volume doubles, $c$ roughly doubles and the same programme is clearly justified; if downtime cost halves because traffic shifts to a mobile app with offline queueing, the programme fails the test and the money is better spent on features. The decision flips on $c$, a business parameter, not on engineering preference.

Edge cases beyond dependency ceilings and uniform SLOs: availability measured at the load balancer while a critical journey is broken for one tenant segment, so the SLO is green during a real outage; planned maintenance excluded from the SLI until it becomes the largest downtime source; SLOs set from a competitor's marketing rather than from user behaviour, where users cannot distinguish 99.9% from 99.99% but the bill can; and reliability work that reduces incident count but increases blast radius, improving the mean while worsening the tail. There is also the ratchet effect: once customers contractually receive four nines, returning to three is a commercial negotiation, not an engineering choice.

Decision rules: if dependency composite availability is below the target, then renegotiate the target or replace dependencies because no amount of local engineering closes a multiplicative gap. If error budget is consistently unspent, then either loosen the SLO or ship faster, because unused budget is reliability bought and never used. If one journey carries most revenue per minute, then tier SLOs and spend on that journey first because uniform nines waste money on low-value paths. If incident causes repeat, then fix known causes before architectural upgrades, because removing a recurring failure buys minutes at the lowest marginal cost. If a contract demands a nine you cannot yet meet, then price the gap explicitly as expected credits, because an unpriced promise is an unbudgeted liability.

### Sources
- [Google SRE Workbook — Error Budget Policy](https://sre.google/workbook/error-budget-policy/)
- [Google SRE Book — Availability Table](https://sre.google/sre-book/availability-table/)

## Cheat sheet

- Downtime/month: 99.9% ≈ 43 min, 99.99% ≈ 4.3 min, 99.999% ≈ 26 s.
- Each nine costs multiples: redundancy, automation, staffing, velocity.
- Tier SLOs by journey; spend where minutes convert to money/trust.
- Composite dependency availability caps your promise.
- Unspent error budget may mean the SLO is taxing velocity needlessly.

---
title: SLI/SLO/error budgets
group: 10 · Reliability & SRE
order: 197
---
# SLI/SLO/error budgets

## Definition

An SLI (service level indicator) is a measured ratio of good events to total events, such as successful requests over all requests or requests faster than a threshold over all requests. An SLO (service level objective) is the target for that ratio over a window, for example 99.9% of requests succeed over 30 days. The error budget is the allowed failure implied by the SLO — the remaining 0.1% — treated as a spendable resource that governs release velocity, reliability work, and alerting. Together they convert 'is the service reliable enough?' from an argument into arithmetic.

## Intuition

Perfection is not a target, it is a budget of zero, and a zero budget means never shipping anything. Error budgets make the trade explicit: if users cannot distinguish 99.95% from 100%, the gap is permission to move fast, and when the budget is spent, reliability work outranks features until it refills. The budget is shared between the team that ships changes and the team that gets paged, which is precisely why it settles arguments that opinions cannot.

## Diagram

```
[Good events / total events] = SLI  vs  SLO target (e.g. 99.9%/30d)
Error budget = 1 - SLO  -->  burn rate  -->  alert / freeze / ship
```

## How it works / Formal theory

Choose SLIs from the user's seat: availability (non-5xx responses), latency (fraction under, say, 300 ms), correctness or freshness where relevant. Ratios of events beat averages because they compose and because a mean latency hides the tail users actually feel. Windows are typically rolling 30 days; budgets refill as old failures age out.

```
error_budget = 1 − SLO            99.9% → 0.1% of events may fail
budget_remaining = allowed_bad − observed_bad (in window)
burn_rate = observed_error_rate / budgeted_error_rate
time_to_exhaustion = budget_remaining / current_burn (events or hours)
```

Burn-rate alerting pages on speed of budget consumption, not on raw error counts: a common scheme pages when 2% of the 30-day budget burns in one hour (burn rate ~14.4× sustained) and tickets at slower burns, catching both outages and slow leaks while ignoring noise that cannot threaten the SLO. Multi-window alerts require both a long and short window to agree, reducing false pages from brief blips.

Policy attaches consequences: budget healthy means normal releases; budget low means freeze risky launches and prioritise reliability; budget exhausted means feature freeze until recovery, with exceptions requiring explicit sign-off. SLOs also cap dependency ambitions — a service cannot promise 99.99% on top of a dependency offering 99.9% without redundancy or graceful degradation. Internal SLOs are usually stricter than external SLAs, leaving margin before contractual penalties.

## Worked example

Hypothetical: an API serves 100 million requests per 30 days with a 99.9% availability SLO, so the error budget is 100,000 failed requests. A bad deploy causes 5% errors for 20 minutes at 2,000 requests/second: 0.05 × 2,000 × 1,200 = 120,000 failures — the entire month's budget in one incident, triggering a feature freeze. Contrast a slow leak at 0.05% errors: half the budget rate, invisible to threshold alerts on error count, but burn-rate alerting at 0.5× still tickets it because sustained for the window it consumes half the budget. The same arithmetic tells product exactly how much risk a launch can spend.

## Comparisons & trade-offs

| Option | Strengths | Costs / when it loses |
|---|---|---|
| 99.9% SLO | ~43 min downtime/month equivalent; achievable by a well-run single-region service | Users notice failures; budget spent by one bad deploy |
| 99.95% SLO | ~22 min/month; forces automation and careful rollouts | Dependency SLOs start to bind; on-call load rises |
| 99.99% SLO | ~4.3 min/month; multi-AZ/region, redundancy everywhere | Cost and complexity climb steeply; change velocity constrained |
| No SLO, uptime vibes | Zero measurement overhead | Every reliability argument is opinion; alerts fire on noise or not at all |

## Failure modes & traps

- Measuring SLI at the server instead of the user edge, excluding load-balancer and network failures users definitely experienced.
- Averaging latency instead of counting requests under a threshold, hiding a miserable tail behind a healthy mean.
- Setting SLOs at 100% or copying a competitor's nines without checking whether dependencies and architecture can support them.
- Alerting on any error-rate spike regardless of budget impact, paging humans for blips that cannot threaten the objective.
- Having an error budget with no policy attached, so exhaustion changes nothing and the budget becomes a dashboard decoration.
- Excluding 'planned maintenance' and bad deploys from the SLI until the number flatters the team and misleads the business.

## Interview follow-ups

**Q1. How do you pick the SLO target?** From user expectations, dependency capabilities, and cost curve: strict enough that meeting it means users are happy, loose enough that the budget funds normal change.

**Q2. What is burn rate and why alert on it?** Observed error rate divided by budgeted rate; it pages proportionally to how fast the budget dies, catching outages fast and slow leaks eventually, without noise pages.

**Q3. What happens when the budget is exhausted?** Pre-agreed policy: feature freeze or heightened launch review, reliability work prioritised, until rolling-window recovery restores budget.

**Q4. SLI vs SLO vs SLA?** SLI is the measurement, SLO the internal target, SLA the contractual promise with penalties — set SLO stricter than SLA for margin.

## Cheat sheet

- SLI = good events / total events, measured at the user edge.
- SLO 99.9% over 30 days → budget 0.1% of events (~43 min downtime equivalent).
- burn_rate = observed / budgeted error rate; page on fast burn, ticket on slow.
- Budget policy must bite: low budget slows launches, exhausted budget freezes features.
- Your SLO cannot exceed dependency SLOs without redundancy or degradation.

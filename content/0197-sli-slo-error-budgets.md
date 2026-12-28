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

## Deep dive — derivations, edge cases and decision rules

An error budget is a rate allowance, and burn-rate alerting is really a statement about time to exhaustion. If the SLO permits error fraction $b = 1 - SLO$ over window $W$, and the current error fraction is $e$, burn rate is $e/b$ and the budget lasts $W \cdot b/e$ at that pace, assuming traffic is uniform. Traffic is rarely uniform, which is why event-based budgets behave differently from time-based ones: an outage at 03:00 with one-tenth the traffic spends one-tenth the event budget of the same outage at noon, even though both last an hour. Composite SLOs multiply: a journey depending serially on components with availabilities $a_i$ cannot exceed $\prod a_i$ unless fallbacks break the chain, so an SLO must be allocated across dependencies like a budget, not wished into existence. Latency SLOs need the same care: requiring 95% of requests under 300 ms permits the slowest 5% to be arbitrarily bad, so pairing a p95 threshold with a p99 threshold bounds both the body and the tail.

$$
burn = \frac{e}{1-SLO}, \qquad
T_{exhaust} = \frac{budget\ remaining}{e \cdot \lambda}, \qquad
A_{journey} \le \prod_i a_i
$$

Statistical noise sets a floor on useful alerting windows. With $N$ events in a window and true error rate $e$, observed errors fluctuate with standard deviation about $\sqrt{N e (1-e)}$, so a low-traffic service cannot distinguish 0.1% from 0.2% errors over an hour; multi-window alerts and minimum-traffic guards exist to keep Poisson noise from paging humans. Rolling windows also create a cliff: a large incident ages out of a 30-day window all at once, restoring budget suddenly rather than gradually, which policy should anticipate.

**Second hypothetical example.** Hypothetical: a checkout service handles 40 million requests per 30 days with a 99.95% SLO, giving a budget of 20,000 failed requests. A payment-provider degradation causes 0.4% errors at a peak rate of 900 requests/s. Burn rate is $0.004/0.0005 = 8$, and failures accumulate at 3.6/s, exhausting the whole budget in about 5,556 seconds, roughly 93 minutes. Sensitivity: if the SLO were tightened to 99.99%, budget falls to 4,000 and the same incident exhausts it in about 19 minutes, while burn rate jumps to 40 — the incident did not change, only the promise did. If traffic halved overnight to 450/s at the same error fraction, exhaustion takes about 186 minutes, showing why event-based budgets forgive off-peak failures that time-based downtime accounting would punish equally.

Further edge cases: synthetic health checks counted as good events, diluting real user failures; retries inflating the denominator so a struggling service looks healthier the more it retries; partial failures where requests succeed but return stale or wrong data, invisible to availability SLIs; a single large customer dominating traffic so the aggregate SLI hides everyone else's outage; and planned load tests deliberately spending budget. Freshness SLOs for pipelines have a similar trap: measuring lag at the consumer hides data that never arrived. SLOs for rare but critical journeys, such as password reset, may have too few events for ratios and need synthetic probes plus per-event review instead.

Decision rules: if a dependency's SLO is looser than your target, then add redundancy, caching, or degradation before promising the tighter number, because multiplication caps you. If traffic is strongly diurnal, then prefer event-based budgets, because user impact scales with requests, not clock time. If burn rate exceeds about 10 sustained over an hour, then page, because exhaustion is measured in hours; if burn is near 1, then ticket, because the fix is engineering, not heroics. If event volume is low, then lengthen windows or use synthetic SLIs, because ratio noise will otherwise dominate. If budget is healthy but a launch is irreversible, then still canary it, because budget measures past permission, not future safety.

### Sources

- [Google SRE Book: service level objectives](https://sre.google/sre-book/service-level-objectives/)
- [Google SRE Workbook: alerting on SLOs](https://sre.google/workbook/alerting-on-slos/)

## Cheat sheet

- SLI = good events / total events, measured at the user edge.
- SLO 99.9% over 30 days → budget 0.1% of events (~43 min downtime equivalent).
- burn_rate = observed / budgeted error rate; page on fast burn, ticket on slow.
- Budget policy must bite: low budget slows launches, exhausted budget freezes features.
- Your SLO cannot exceed dependency SLOs without redundancy or degradation.

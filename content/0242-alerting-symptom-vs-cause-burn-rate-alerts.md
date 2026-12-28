---
title: Alerting: symptom vs cause, burn-rate alerts
group: 12 · Observability
order: 242
---
# Alerting: symptom vs cause, burn-rate alerts

## Definition
Alerting is deciding which conditions wake a human, and symptom-based alerting pages on user-visible harm (error ratio, latency versus SLO) rather than causes (CPU high, disk 80%). Burn-rate alerts, from Google SRE practice, page when the error budget is being consumed fast enough to exhaust it in a defined window: a burn rate of 1 consumes the budget exactly over the SLO window, 10 means ten times too fast. Multi-window burn-rate alerts combine a long window (significance) with a short window (recency) to page quickly on real incidents while ignoring blips.

## Intuition
Cause-based alerts page for things that often do not matter (CPU spikes during batch) and miss things that do (a bad deploy returning errors at low CPU). Symptoms are what users experience and what SLOs promise, so alerting on symptom burn aligns pages with harm. Causes belong on dashboards and in runbooks as diagnostic context, and as lower-severity tickets for capacity or hygiene.

## Diagram

```
[SLO burn rate] --fast burn 14.4 (1h+5m)--> [Page]
                --slow burn 1-3 (days)-----> [Ticket]
   symptom-based: page on user harm, not CPU
```

## How it works / Formal theory
**SLO and budget maths.** For a 99.9% availability SLO over 30 days, the error budget is 0.1% of requests (or minutes): about 43 minutes of full outage equivalent. Burn rate:

```
burn rate = observed error ratio / budget error ratio
          = observed error ratio / (1 - SLO)
```

At 1% errors against a 99.9% SLO, burn = 0.01/0.001 = 10 — budget exhausted in 3 days instead of 30. Canonical multi-window thresholds (Google SRE workbook): page at burn 14.4 over 1h (and 5m) — 2% of budget in an hour; page at burn 6 over 6h (and 30m); ticket at burn 3 over 24h and burn 1 over 3 days. Fast burn pages, slow burn tickets: urgency proportional to time-to-exhaustion.

**Alert design rules.** Every page must be actionable, urgent, and tied to user impact or imminent budget exhaustion; if the runbook says 'ignore if X', the alert is wrong. Include in the alert: service, SLO, current burn, window, dashboard and runbook links, recent deploys. Deduplicate and group (one incident, one page), inhibit downstream alerts when an upstream cause is already paging, and route by ownership with escalation. Measure alert quality: pages per week, precision (fraction requiring action), time to acknowledge/mitigate; a team paged nightly for noise will sleep through the real one — alert fatigue is a reliability risk, not a morale footnote.

**Latency and saturation alerts.** Latency SLOs use histogram percentiles versus threshold (e.g. 99% of requests under 500 ms) with the same burn machinery. Saturation signals (queue age, pool waiters, disk forecast) make good ticket-level or predictive alerts; they page only when user impact is imminent and symptom alerts would fire too late (e.g. disk full in 2 hours). Absence-of-signal alerts (no data, cron job not run, pipeline lag) catch silent failures that error ratios miss.

## Worked example
Hypothetical: payments API, SLO 99.95% success over 30 days → budget 0.05% errors. At 10:00 a deploy raises error ratio to 0.8%: burn = 0.008/0.0005 = 16. The 1h/5m page threshold (burn 14.4) fires within roughly 10 minutes once the 5-minute window confirms, having consumed about burn 16 × (10 min / 43,200 min) ≈ 0.4% of the budget — trivial — early page, small cost. Contrast a slow leak: error ratio 0.15% (burn 3) never trips fast pages but tickets via the 24h window before the budget dies in 10 days. Meanwhile a CPU>85% cause alert would have paged twice that week for harmless batch peaks and missed the deploy entirely (errors at 30% CPU). Modelled page load: 2–4 actionable pages/month for this service versus 30+ cause-based pages, most unactionable.

## Comparisons & trade-offs
| Alert type | Basis | Urgency fit | Noise risk | Example |
|---|---|---|---|---|
| Burn-rate page | SLO budget consumption | Real user harm | Low if windows tuned | Burn 14.4 (1h+5m) |
| Burn-rate ticket | Slow budget leak | Days to act | Low | Burn 1–3 over days |
| Symptom threshold | Error ratio/latency | Harm, cruder | Medium | p99 > 1s for 10m |
| Cause threshold | CPU/disk/queue | Diagnosis, capacity | High | CPU > 85% |
| Absence alert | Missing data/jobs | Silent failure | Low | No heartbeat 15m |
| Forecast alert | Saturation trend | Preventive | Medium | Disk full in <24h |

## Failure modes & traps
- **Paging on causes** (CPU, memory, single-host down behind a load balancer) that users never feel.
- **Single short windows** paging on 1-minute blips; pair long+short windows for significance and recency.
- **Alerts without runbooks, owners, or dashboard links** — a page that starts with archaeology.
- **Thresholds copied from another service** with different SLOs and traffic shapes.
- **No alert-quality metrics**: precision and pages/week unmeasured, fatigue unaddressed.
- **Alerting on averages** hiding tail latency burn.
- **Every microservice paging independently** during one upstream outage; group/inhibit by dependency.

## Interview follow-ups
**Q: What burn rate pages versus tickets?** A: Fast burn pages: ~14.4 over 1h/5m and 6 over 6h/30m in the canonical table. Slow burn (3 over a day, 1 over three days) tickets. The principle: urgency follows time-to-budget-exhaustion.

**Q: Why multi-window alerts?** A: The long window proves significance (enough budget at stake), the short window proves it is still happening — fast detection without paging on resolved blips.

**Q: When are cause-based alerts justified?** A: When symptoms would fire too late: disk-full forecasts, certificate expiry, queue age heading to breach, absent heartbeats. Usually ticket severity unless impact is imminent.

**Q: How do you fight alert fatigue?** A: Measure pages/week and precision per alert, delete or demote unactionable alerts, group related pages, and require every paging alert to name its user impact and runbook.

**Q: Latency SLO alerting mechanics?** A: Define good events (requests under threshold), compute the ratio from histograms, and apply identical burn-rate windows to the latency budget.

## Deep dive — derivations, edge cases and decision rules

**Detection time and budget spent before the page.** A burn-rate alert is a trade between detection speed and false pages, and the trade can be derived. For an SLO window of length $W$ (say 30 days) and a sustained burn rate $b$, the fraction of the total error budget consumed after time $t$ is $b t / W$. A page threshold of $b = 14.4$ evaluated over one hour therefore corresponds to spending $14.4 \times 1 / 720 = 2\%$ of the monthly budget within that hour — that is the real meaning of the canonical number. The short confirmation window exists for a statistical reason: an error ratio estimated from $n$ requests has standard error roughly $\sqrt{p(1-p)/n}$, so at low traffic a handful of errors produces a huge apparent burn. Formally, the observed ratio $\hat{p}$ over a window with $n$ requests should only page when $\hat{p}$ exceeds the budget ratio $p_0 = 1 - \mathrm{SLO}$ by a margin large compared with that standard error:

$$b = \frac{\hat{p}}{p_0}, \qquad \sigma_{\hat{p}} \approx \sqrt{\frac{\hat{p}(1-\hat{p})}{n}}$$

This is why the same thresholds cannot be copied between a service handling 10 requests/s and one handling 10,000: the low-traffic service needs longer windows or count-based floors (for example, at least 20 errors) before its burn estimate means anything.

**Second example (hypothetical).** Consider a search API with a 99.9% SLO ($p_0 = 0.001$) handling 300 requests/s at peak and 40 requests/s overnight. A bad config push raises the error ratio to 2%, a burn of $0.02/0.001 = 20$. At peak, the 5-minute window contains 90,000 requests and about 1,800 errors, so the estimate is precise and the page fires quickly, having spent roughly $20 \times (10/43{,}200) \approx 0.46\%$ of the monthly budget. Overnight, the same 2% over 5 minutes is 12,000 requests and 240 errors — still statistically solid. Sensitivity: halve overnight traffic again to 20 requests/s and a milder fault at 0.4% errors (burn 4) yields only about 24 errors in 5 minutes, where Poisson noise is $\sqrt{24} \approx 5$, a 20% relative error; the alert still works but threshold crossings get ragged. Tighten the SLO to 99.95% instead and every burn doubles for the same error ratio, so yesterday's ticket-level leak becomes a page — SLO changes must ship with alert retuning, not after it.

**Edge cases beyond the usual list.** Retries can game the denominator: if clients retry failed requests and each attempt counts as an event, good events inflate and burn is understated precisely during outages. Partial regional failures dilute global burn — one region at 30% errors may be 3% globally — so burn should be computed per region for user-facing SLOs. Planned maintenance and load tests burn budget legitimately and need exclusion windows that are themselves audited, or they become a hiding place. Metrics pipeline delay shifts every window: a 10-minute ingestion lag turns a 5-minute confirmation window into archaeology. Finally, dependency-caused burn pages the victim service; without dependency attribution in the alert payload, the wrong team gets woken.

**Decision rules.** If time-to-budget-exhaustion at current burn is under about two days, then page, because human response time must fit inside the remaining budget. If traffic is so low that the short window holds fewer than a few hundred requests, then lengthen windows or add an error-count floor, because ratio estimates are noise-dominated. If a cause-based signal (disk, certificate, quota) predicts impact sooner than symptoms will show it, then alert on the cause at ticket severity with a forecast horizon, because symptom alerting would fire too late. If an alert's precision over a quarter is below roughly one actionable page in three, then demote or delete it, because fatigue costs more reliability than the alert buys.

### Sources
- [Google SRE Workbook: Alerting on SLOs](https://sre.google/workbook/alerting-on-slos/)
- [Google SRE Book: Monitoring Distributed Systems](https://sre.google/sre-book/monitoring-distributed-systems/)

## Cheat sheet
- Page on symptoms/SLO burn, ticket on slow burn and causes; causes live on dashboards.
- `burn = error ratio / (1 − SLO)`; 99.9% SLO, 1% errors → burn 10, budget gone in 3 days.
- Canonical: page 14.4 (1h+5m), 6 (6h+30m); ticket 3 (24h), 1 (3d).
- Every page: owner, runbook, dashboard, recent deploys; group and inhibit duplicates.
- Measure pages/week and precision; absence-of-signal alerts catch silent failures.

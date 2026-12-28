---
title: AI SLOs, dashboards and alerting on quality + cost + latency
group: 17 · Latest AI systems design
order: 394
---
# AI SLOs, dashboards and alerting on quality + cost + latency

## Definition
An AI SLO (service-level objective) is a target for a measurable service-level indicator (SLI) of an AI feature over a window — for example, 92% of tasks succeed, p95 TTFT under 1.5s, cost per successful task under $0.05 — with an error budget that governs release pace. Unlike classic uptime SLOs, AI SLOs must cover quality (stochastic, judge-measured), safety (invariant violations), latency and cost simultaneously, because a system can be up, fast and cheap while being wrong.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| quality+cost+laten |     | AI SLOs            |     | dashboards/alerts  |
| cy signals         | --> |                    | --> |                    |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- error budget action ----+
```

## Intuition
Dashboards answer "what is happening?"; SLOs answer "is it good enough, and what do we do when it is not?" The error-budget idea transfers: if quality budget is burning fast, freeze risky prompt/model changes and spend effort on reliability; if budget is healthy, ship faster. Without pre-agreed thresholds, every regression becomes a negotiation.

## How it works / Formal theory
SLI selection per feature: task success rate (state checks or calibrated judge on sampled traffic), critical-slice success floors, safety violation rate (target near zero, alert on any confirmed severe incident), TTFT/total latency percentiles, availability of the AI path (including fallback behaviour), cost per successful task, and freshness SLIs where relevant (index lag, data staleness). Each SLI needs a measurement definition: population, sampling, grader version, window.

Error budget maths:

```
budget = 1 - SLO_target            # e.g. 8% failure allowed at 92% success
burn_rate = observed_failure_rate / budget
alert if burn_rate > 2 over 1h and > 1 over 6h   # multi-window, classic pattern
```

Quality SLIs are estimates from samples, so alerting must incorporate sample size: a 5-point drop on 40 graded samples is noise; on 4,000 it is an incident. Use confidence-bound alerting — alert when the lower confidence bound of success rate breaches the SLO — or sequential tests. Judge-measured SLIs also inherit judge drift risk; pair with deterministic outcome signals (escalation, abandonment, task completion) that cannot be gamed by judge changes.

Dashboard design: one page per feature with SLO status and burn rate at top, then quality by slice/version, latency decomposition, cost per task, and exemplar traces for failures. Deploy markers for prompt/model/harness versions on every chart. Alert routing: quality burn → feature team; safety violations → immediate page; cost burn → slower ticket unless extreme (runaway loops page).

## Worked example
Hypothetical: a document-QA feature sets SLOs: answer success ≥90% (judge on 3% stratified sample, ~6,000 grades/day, CI width ≈±0.8pt), citation validity ≥98% (deterministic), p95 TTFT ≤2s, cost/successful answer ≤$0.03. Burn-rate alert fires: success lower bound 87.5% over 6h, burn 2.4x. Version segmentation shows prompt v41, deployed that morning, accounts for the drop, concentrated in multi-document questions. Rollback to v40 restores burn to 0.6x within two hours; v41 returns after a retrieval fix passes the core eval gate. Separately, a cost alert (cost/task +40% over a day, quality flat) traces to a retry loop against a degraded tool — capped by harness budget, ticket rather than page because user impact was nil.

SLO review cadence closes the loop: monthly review of burn, budget consumption and near-misses, with targets tightened as the system matures or renegotiated when product scope changes. New features launch with provisional SLOs and a date to firm them up from observed data. Alert quality itself is measured — pages per month, false-positive rate, time to acknowledge — because an SLO system that pages noise will be muted, leaving real quality incidents unannounced.

## Comparisons & trade-offs
| SLI family | Example | Measurement | Alert style |
|---|---|---|---|
| Quality | Task success ≥92% | Sampled judge/state checks | Burn rate + CI |
| Safety | Severe violations = 0 | Invariant checks, reports | Immediate page |
| Latency | p95 TTFT ≤1.5s | Serving telemetry | Burn rate |
| Cost | ≤$0.05/successful task | Token/tool accounting | Burn rate, slower |
| Availability | AI path up ≥99.9% | Synthetic + real probes | Classic SLO alerting |
| Freshness | Index lag ≤15 min | Pipeline telemetry | Threshold |

## Failure modes & traps
- SLOs only on uptime/latency while quality silently rots — the system is reliably wrong.
- Alerting on raw judge score movements without sample-size or judge-version context.
- Single aggregate quality SLI hiding a critical slice in breach.
- Dashboards without deploy/version markers, so every incident starts with "what changed?" archaeology.
- Error budgets with no agreed consequence; burn alerts get acknowledged and ignored.
- Cost alerts on total spend, which fires on legitimate traffic growth and trains ignoring.

## Interview follow-ups
**Q: How do you SLO something stochastic and judge-measured?** A: Define SLI with sampling and grader version pinned; alert on confidence-bound breach and burn rate; corroborate with outcome signals.
**Q: Quality budget exhausted — what happens?** A: Pre-agreed policy: freeze non-essential prompt/model changes, prioritise reliability fixes, require eval-gate evidence to resume.
**Q: Safety SLO formulation?** A: Zero-tolerance for severe classes with immediate paging; rate-based budgets only for low-severity quality issues.
**Q: Dashboard essentials?** A: SLO/burn at top, slice and version breakdowns, latency decomposition, cost per success, failure exemplars, deploy markers.
**Q: Cost SLO without punishing growth?** A: Normalise per successful task by segment; alert on unit-cost burn, not total spend.

## Deep dive — derivations, edge cases and decision rules

### Budgets in requests, not percentages

An error budget becomes operational when converted into countable failures over a window. For $N$ tasks and success target $q$, allowed failures are $N(1-q)$; burn rate compares the observed failure fraction with $1-q$. Quality SLIs estimated from judged samples add a second constraint: the estimate $\hat p$ has standard error $\sqrt{\hat p(1-\hat p)/n}$, so an alert threshold must clear both the SLO line and sampling noise. A compact way to combine them is to alert on the lower confidence bound,

$$
\hat p - z\sqrt{\frac{\hat p(1-\hat p)}{n}} < q
\quad\text{together with a minimum burn-rate condition,}
$$

rather than on the point estimate alone. Cost and latency SLIs have no sampling problem of this kind, since they are measured on all traffic, but they inherit segmentation problems: a cheap average can coexist with an enterprise slice breaching its unit-cost ceiling.

Consider a hypothetical code-review assistant completing 1.2 million reviews per week, with a 93% useful-review SLO judged on a 1.5% sample. The weekly budget is 84,000 failed reviews. Judging yields 18,000 grades weekly, about 2,570 daily; near $p=0.93$ the daily standard error is roughly 0.5 percentage points, so a one-day dip to 92% is only about two standard errors and deserves investigation, not a freeze. If sampling rises to 6%, daily grades reach about 10,300 and the standard error halves to 0.25 points, but judge spend quadruples. Sensitivity therefore trades detection speed against grading cost directly: to detect a one-point drop within six hours instead of a day, sampling must rise roughly fourfold during the incident window, which suggests adaptive sampling that increases when burn rate first moves.

Suppose instead the failure is concentrated: reviews of infrastructure-as-code are 4% of traffic with 82% success, while everything else runs at 94%. The aggregate is about 93.5%, comfortably inside target, yet that slice burns its own implicit budget at $(0.18)/(0.07)\approx2.6$ times the allowed rate. Without a slice floor, the SLO system reports health while a strategically important segment fails one review in five.

Other edge cases are quieter. Judge upgrades shift scores without any product change, so grader version belongs inside the SLI definition and re-baselining needs overlapping grades. Latency SLOs measured only on completed requests reward aggressive timeouts that convert slow successes into fast failures. Cost-per-success can be gamed by refusing expensive tasks, which is why completion rate must sit beside it. Safety signals should not be averaged into a budget at all when a single confirmed severe violation demands action.

Decision rules: if burn exceeds 2 over one hour and 1 over six hours on a fully measured SLI, then page the owning team and halt risky releases. If a judged SLI breaches only on its point estimate while the confidence bound stays above target, then raise sampling temporarily instead of rolling back. If an aggregate is green but a named critical slice breaches its floor, then treat the feature as in breach. If cost burn rises with quality and latency flat, then look for retry loops, cache collapse or routing drift before touching prompts. If the budget is exhausted, then reliability work pre-empts feature launches until burn returns below 1 for a full window.

Alert fatigue can be budgeted like any other error. If a team can actionably respond to perhaps eight pages per month, and each SLO alert has an estimated false-positive rate, the sum of expected false pages must stay well under that capacity or responders learn to ignore the channel. Track page precision per alert, meaning the fraction followed by a real mitigation, and demote alerts below an agreed precision to tickets. If precision cannot be measured because pages close without notes, then the alerting system lacks the feedback data needed to tune itself.

### Sources
- [Google SRE Workbook: Alerting on SLOs](https://sre.google/workbook/alerting-on-slos/)
- [Google SRE Book: Service Level Objectives](https://sre.google/sre-book/service-level-objectives/)

## Cheat sheet
- AI SLOs span quality, safety, latency, cost, availability, freshness.
- Burn-rate alerting with multi-window rules; quality alerts need sample-size/CI awareness.
- Pin grader version in SLI definition; corroborate judge SLIs with user outcomes.
- Slice floors alongside aggregates; version markers on every chart.
- Error budget must have agreed consequences or it is decoration.

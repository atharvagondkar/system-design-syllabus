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

## Cheat sheet
- AI SLOs span quality, safety, latency, cost, availability, freshness.
- Burn-rate alerting with multi-window rules; quality alerts need sample-size/CI awareness.
- Pin grader version in SLI definition; corroborate judge SLIs with user outcomes.
- Slice floors alongside aggregates; version markers on every chart.
- Error budget must have agreed consequences or it is decoration.

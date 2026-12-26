---
title: Regression gates in CI for prompts, models and harness changes
group: 17 · Latest AI systems design
order: 388
---
# Regression gates in CI for prompts, models and harness changes

## Definition
A regression gate is an automated check in the delivery pipeline that blocks promotion of a change — prompt edit, model swap, harness/tool change, retrieval update — when evaluation results degrade beyond defined thresholds. It applies software CI discipline to AI components whose behaviour is stochastic and whose "tests" are statistical: suites of cases, graders, and pass criteria expressed as effect sizes with uncertainty, not exact assertions.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| prompt/model       |     | CI eval gate       |     | ship or block      |
| change             | --> |                    | --> |                    |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- prod monitoring ----+
```

## Intuition
Prompts and models change behaviour everywhere at once, including places nobody thought to look. Without gates, every improvement is a gamble and every incident is a surprise. With gates, the question "is this change safe to ship?" has a pre-agreed, evidence-based answer that does not depend on who is on call or how convincing the demo looked.

## How it works / Formal theory
Pipeline tiers by speed and cost: (1) smoke suite — 50–200 deterministic/fast cases, minutes, runs on every commit; (2) core suite — 500–2,000 cases with judge grading, tens of minutes, runs on merge candidates; (3) deep suite — full golden set, adversarial suite, simulation episodes, nightly or pre-release. Changes declare their type, and the required tier scales with blast radius: a typo fix in a help string is not a model migration.

Gate criteria should be statistical and slice-aware:

```
block if: overall_pass_delta < -1.0pt with 95% CI excluding 0
       or any critical slice delta < -3pts (n_slice >= 50)
       or safety invariant failures > 0
       or cost_per_task_delta > +15% or p95_latency_delta > +20%
warn if: delta negative but CI includes 0  -> require human review / larger run
```

Paired evaluation (same cases, candidate vs incumbent) is essential for sensitivity. Non-determinism: fix seeds/temperature where possible, run k trials for agent suites, and treat flaky cases (pass rate near 50% across reruns) as suite bugs to fix or quarantine with an owner and expiry.

Model upgrades deserve special handling: provider models change under the same name, so pin versions where offered, run the deep suite on a schedule against the pinned production version to detect silent drift, and treat a forced migration as a full re-validation.

Gate outputs must be actionable: failing cases grouped by slice and failure class, diffs vs incumbent outputs, links to traces. A red gate with no diagnosis trains teams to override gates.

## Worked example
Hypothetical: a team ships prompt changes several times a week. Smoke suite (120 cases, deterministic + small judge) runs in 4 minutes per commit at $0.60/run. Core suite (900 cases, large judge, paired vs production prompt) runs pre-merge in 25 minutes at ~$14. One change improves overall pass by +1.8 points but drops the refunds slice by 6 points (n=140, CI excludes zero) — gate blocks; inspection shows the new prompt discourages escalation language that refund policy requires. The prompt is revised, refunds recover to -0.4, overall +1.5, gate passes. Quarterly, the deep suite (golden + adversarial + simulation, ~$220/run) runs before model version bumps. Override rate is tracked: 3 overrides in a quarter, each requiring a named approver and a follow-up ticket.

## Comparisons & trade-offs
| Gate tier | Cases | Runtime | Cost/run | Catches |
|---|---|---|---|---|
| Smoke (per commit) | 50–200 | Minutes | <$1 | Gross breakage, format |
| Core (pre-merge) | 500–2,000 | 15–45 min | $5–50 | Slice regressions, cost/latency |
| Deep (nightly/release) | Full + adversarial + sim | Hours | $100s | Safety, reliability, drift |
| Shadow/canary | Live traffic | Hours–days | Judge sampling | Distribution reality |

## Failure modes & traps
- Thresholds set tighter than suite noise, so gates flap and get ignored or overridden by default.
- Aggregate-only gates hiding critical-slice collapse.
- Judge or dataset changes landing in the same PR as the prompt change, moving the ruler and the measurement together.
- Quarantining flaky cases forever instead of fixing rubrics or harness nondeterminism.
- Gating quality but not cost/latency, shipping a "better" prompt that doubles tokens per task.
- No drift detection on pinned production models; the first signal is user complaints.

## Interview follow-ups
**Q: How do you set gate thresholds?** A: From suite noise (paired CI width) and business cost of regression per slice; critical slices get hard floors, overall gets effect-size + CI rules.
**Q: Evals are flaky — now what?** A: Measure per-case flip rate, fix ambiguous rubrics, increase trials for stochastic paths, quarantine with owner/expiry as a last resort.
**Q: Prompt change vs model change gating?** A: Model change is higher blast radius: deep suite + shadow + canary. Prompt changes get core suite, escalating if they touch policy/safety text.
**Q: Gate blocks a launch deadline?** A: Pre-agreed override path with named approver, documented risk and follow-up; track override rate as a health metric.
**Q: How do you keep CI eval cost sane?** A: Tiering, judge cascades, caching graded outputs, running deep suites nightly rather than per commit.

## Cheat sheet
- Tier gates: smoke per commit, core pre-merge, deep nightly/release, shadow/canary for reality.
- Paired comparisons; block on effect size + CI, critical-slice floors, safety invariants, cost/latency deltas.
- Never change ruler (judge/dataset) and candidate in the same change.
- Actionable failure reports: slices, classes, output diffs, trace links.
- Track overrides and flaky cases; both are gate-health metrics.

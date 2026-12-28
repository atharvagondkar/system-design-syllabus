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

## Deep dive — derivations, edge cases and decision rules

### Many slices create many chances to false-block

A gate that tests $S$ slices at per-slice false-block rate $\alpha$ has family-wise false-block probability approximately

$$
P(\mathrm{any\ false\ block})=1-(1-\alpha)^S.
$$

With $S=40$ slices and $\alpha=0.05$, that probability is $87\%$: the gate will almost always block something by chance. Bonferroni correction uses $\alpha/S$, controlling family-wise error but reducing power for small slices. A better design separates critical slices, where hard floors justify strong protection, from exploratory slices reported with false-discovery control. Sequential reruns create the mirror problem. If a failing change can be rerun until it passes, and each run has false-pass probability $\beta$ under a real regression, then $r$ reruns give pass probability $1-(1-\beta)^r$. Gate policy must therefore fix rerun rules in advance, log every attempt and distinguish infrastructure retries from statistical re-rolls. Cost follows tiering: expected spend per change is smoke cost plus probability of reaching core multiplied by core cost, plus probability of reaching deep multiplied by deep cost. Cheap early tiers save money only when they catch failures without false-blocking good changes into repeated expensive runs.

### Embedding migration for enterprise search

Consider a hypothetical enterprise-search team migrating embedding models. The core gate runs 1,600 paired queries; candidate recall at ten improves overall from $78.4\%$ to $79.6\%$. Discordance is $11\%$, giving paired standard error near $\sqrt{0.11/1600}=0.83$ points, so the $1.2$-point gain is not yet decisive. Slice analysis shows legal-contract queries, $n=180$, falling by $4.1$ points, while general policy queries rise. If legal is a critical slice with a two-point floor, the gate blocks despite the aggregate gain. Sensitivity to slice size matters: at $n=180$ and discordance $14\%$, standard error is about $2.8$ points, so the observed drop could be noise; expanding legal cases to $720$ would halve standard error to $1.4$ points and make the decision firmer. The team instead runs a targeted legal expansion plus shadow traffic, finding a real $3.4$-point drop caused by chunking changes bundled with the embedding migration. Separating those changes lets the embedding ship with old chunking for legal collections. Gate economics are favourable: core runs cost a hypothetical USD 38, targeted expansion USD 22, while a bad migration would degrade search for 30,000 employees. The expensive option is not evaluation; it is an unmeasured rollback.

### Gate pathologies

Teams can game thresholds by splitting a failing slice into smaller pieces until each lacks statistical power. Judge upgrades bundled with candidate changes move the ruler. Caching graded outputs by prompt hash can accidentally reuse scores after tool or retrieval changes if the cache key omits those versions. Flaky cases near $50\%$ pass rate consume rerun budget and teach engineers to ignore red gates. Latency gates measured on idle CI runners miss production queueing, while cost gates using list prices miss cache-hit changes. Overrides without expiry become permanent policy. A healthy gate reports its own metrics: false-block investigations, override rate, rerun count, flaky-case age and time from red gate to diagnosis. Without those, the organisation cannot tell whether the gate is strict, noisy or merely slow.

### Pipeline rules

- If more than twenty slices are gated, then separate critical hard floors from exploratory false-discovery reporting.
- If a critical slice has under 200 paired cases, then expand it before using its delta as a blocking decision.
- If a change is rerun for statistical reasons, then count every attempt in the gate record and cap reruns at two.
- If judge, dataset, retrieval or tool versions change, then include them in cache keys and comparison identity.
- If override rate exceeds $10\%$ of merges in a month, then recalibrate thresholds or suite quality before adding new gates.

### Sources
- [GitHub Actions documentation](https://docs.github.com/en/actions)
- [OpenAI Evals framework](https://github.com/openai/evals)

## Cheat sheet
- Tier gates: smoke per commit, core pre-merge, deep nightly/release, shadow/canary for reality.
- Paired comparisons; block on effect size + CI, critical-slice floors, safety invariants, cost/latency deltas.
- Never change ruler (judge/dataset) and candidate in the same change.
- Actionable failure reports: slices, classes, output diffs, trace links.
- Track overrides and flaky cases; both are gate-health metrics.

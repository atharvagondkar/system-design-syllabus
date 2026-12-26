---
title: Golden datasets: construction, coverage, contamination, refresh
group: 17 · Latest AI systems design
order: 382
---
# Golden datasets: construction, coverage, contamination, refresh

## Definition
A golden dataset is a curated, versioned set of evaluation cases — inputs plus expected behaviour, reference answers, rubrics or executable checks — used to judge whether a model, prompt or agent change is an improvement. "Golden" means labels are trusted enough to gate releases, which implies human review, documented labelling guidelines and known provenance for every case. It is distinct from training data (used to change weights) and from raw production logs (unlabelled, biased toward whatever users happened to ask).

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| real failures      |     | golden dataset     |     | eval runs          |
|                    | --> | (versioned)        | --> |                    |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- refresh, avoid contamination ----+
```

## Intuition
A golden set is a measurement instrument. Like a thermometer, its value depends on calibration (label quality), range (coverage of the input space) and stability (not drifting silently between runs). A 200-case set of easy, happy-path questions measures almost nothing; a smaller set stratified across difficulty, intent, language, risk and known failure classes measures a great deal.

## How it works / Formal theory
Construction sources, in rough order of value: (1) real production failures and escalations, scrubbed and labelled; (2) real production successes sampled across slices; (3) expert-authored edge cases targeting policy boundaries; (4) synthetic generation from templates or a strong model, human-filtered; (5) public benchmarks, used cautiously because of contamination.

Coverage is managed with a matrix: rows are intents/tasks, columns are modifiers (language, length, ambiguity, adversarial framing, missing information, tool failure). Each cell gets a quota proportional to traffic share × risk weight. Track coverage as the fraction of production traffic whose slice has at least, say, 30 golden cases.

Label quality: dual annotation on a sample, adjudication of disagreements, and inter-annotator agreement (Cohen's kappa; below ~0.6 the rubric, not the annotators, is usually broken).

Contamination has three forms: training contamination (cases in model pretraining/fine-tuning), prompt contamination (cases or near-duplicates in few-shot examples), and selection contamination (repeatedly tuning against the same set until it stops generalising — adaptive overfitting). Defences: hold out a private refresh set never used for tuning, rotate cases, check n-gram/embedding overlap against prompts, and prefer freshly collected production cases that postdate model training cutoffs.

Refresh cadence: add cases continuously from production failures; retire cases that every candidate passes for several releases (they no longer discriminate) into a smoke suite; re-label when policy changes, with dataset version bumps so score changes are attributable.

```
discrimination(case) = variance of pass/fail across recent candidate versions
retire if pass_rate > 0.98 across last 5 versions and slice is low-risk
```

## Worked example
Hypothetical: a claims-processing assistant builds a 1,500-case golden set: 600 from production (stratified by claim type and outcome), 400 expert edge cases (missing documents, conflicting dates, suspected fraud phrasing), 300 synthetic variants human-checked, 200 adversarial (prompt injection inside uploaded documents). Labelling: two annotators per case at $1.20/case ≈ $3,600, kappa 0.78 after one rubric revision. Coverage audit shows non-English claims are 9% of traffic but 2% of cases; 120 cases added. Quarterly refresh adds ~150 failure-derived cases and retires ~100 saturated ones. A held-out 300-case "sealed" set, refreshed twice a year and never used in tuning, checks adaptive overfitting: when the tuning set gains 3 points but sealed gains 0.4, the team knows it is overfitting.

## Comparisons & trade-offs
| Source | Realism | Label cost | Contamination risk | Best for |
|---|---|---|---|---|
| Production failures | Highest | Medium (scrub+label) | Low if recent | Regression prevention |
| Production sample | High | Medium | Low | Distribution coverage |
| Expert-authored | Medium | High | None | Policy/edge boundaries |
| Synthetic | Variable | Low | Medium (generator bias) | Volume, rare combos |
| Public benchmarks | Low–medium | Zero | High | Sanity checks only |

## Failure modes & traps
- Happy-path bias: cases mirror the demo script, not angry users with typos and missing data.
- Label leakage in the input: case text contains hints ("as a refund-eligible customer…") absent in production.
- Stale goldens: policy changed, expected answers did not; models get punished for being right.
- Duplicate clusters: 80 near-identical cases make one behaviour worth 5% of the score.
- Synthetic monoculture: generated cases share the generator's phrasing, so scores flatter models from the same family.
- No provenance: nobody knows where a case came from, so nobody dares delete it.

## Interview follow-ups
**Q: How many cases do you need?** A: Enough per important slice to detect the regression size you care about — ~30/slice for coarse signals, hundreds for 2-point detection; total typically 500–3,000 for a mature feature.
**Q: How do you stop the team overfitting the set?** A: Sealed holdout, rotation, failure-driven additions, and judging changes also on shadow traffic.
**Q: Reference answers or rubrics?** A: Rubrics with criteria and examples scale better for open-ended output; exact references suit extraction/classification. Hybrid: rubric plus a reference for calibration.
**Q: A case is ambiguous and annotators split?** A: Fix the rubric or split the case; persistent ambiguity means the product behaviour itself is undefined — escalate to policy owners.
**Q: Can synthetic data replace production cases?** A: For coverage of rare combinations yes, after human filtering; for measuring real distribution performance, no.

## Cheat sheet
- Golden = trusted labels + provenance + versioning; used for gating, not training.
- Build from failures first, then stratified production, experts, filtered synthetic.
- Coverage matrix: intent × modifier, quotas ∝ traffic × risk; audit against live traffic.
- Kappa < ~0.6 → fix rubric. Retire saturated cases; add failure cases continuously.
- Defend against training, prompt and selection contamination; keep a sealed holdout.

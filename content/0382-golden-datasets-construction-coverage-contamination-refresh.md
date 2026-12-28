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

## Deep dive — derivations, edge cases and decision rules

### Coverage cells multiply faster than budgets

A coverage matrix with $I$ intents and $M$ modifiers has $IM$ cells. Requiring $r$ cases per cell implies $N=rIM$ before risk weighting. With 24 intents, 8 modifiers and $r=25$, the set already needs 4,800 cases. Full factorial coverage is usually impossible, so allocation should follow expected loss: cases in a cell reduce uncertainty roughly as $1/\sqrt{n_c}$, while harm scales with traffic share $w_c$ and severity $h_c$. A useful allocation heuristic is

$$
n_c \propto \sqrt{w_c h_c},
$$

which concentrates cases where uncertainty reduction buys the most risk reduction, rather than spreading them evenly. Label agreement needs similar care. Cohen's $\kappa=(p_o-p_e)/(1-p_e)$ can look low when one label dominates, because expected agreement $p_e$ is high. A set with $94\%$ raw agreement but $p_e=0.90$ yields $\kappa=0.40$, signalling that rare-class agreement, not overall diligence, is the problem. Contamination risk compounds through reuse: if each tuning round has even a $2\%$ chance of leaking a sealed case into prompts or training, after 30 rounds the chance at least one leak occurred is $1-0.98^{30}\approx45\%$. Access control is therefore a statistical safeguard, not bureaucratic decoration.

### Multilingual banking chatbot, rebuilt by risk

Consider a hypothetical banking assistant whose golden set has 2,400 cases across payments, cards, loans and account access in five languages. Traffic analysis shows one language is $18\%$ of conversations but only $4\%$ of cases, while fraud-adjacent card-freeze requests are $1\%$ of traffic and $3\%$ of cases. Applying $n_c\propto\sqrt{w_ch_c}$ with severity weights might move 260 cases toward the underrepresented language and keep card-freeze coverage high despite low traffic. Sensitivity to severity is instructive. If card-freeze severity weight rises from 5 to 20, its allocation multiplier doubles because $\sqrt{20/5}=2$, potentially crowding out loan-disclosure cases whose errors create regulatory exposure. The matrix must therefore cap any single cell and reserve minimums for regulated slices. Refresh dynamics also matter. If $8\%$ of cases become obsolete each quarter through policy or product changes, only $0.92^4\approx72\%$ of an untouched set remains current after a year. Replacing 200 cases quarterly costs, at a hypothetical USD 6 per fully adjudicated case, USD 1,200 per quarter, far less than misreading a release decision caused by stale labels. A sealed 400-case holdout refreshed semiannually provides the adaptive-overfitting check: tuning-set gains exceeding sealed gains by more than two points trigger investigation.

### Contamination and decay in disguise

Near-duplicates can contaminate without exact overlap when synthetic variants share account numbers, phrasing templates or solution structure with tuning examples. Public benchmark cases may enter through vendor model updates even if the team never trained on them. Labels decay when a fee schedule changes but expected answers still cite the old amount; version metadata must bind each case to policy effective dates. Sampling production failures overrepresents users who complain, underrepresenting silent abandonment. Expert-authored cases can encode one specialist's interpretation where policy is genuinely ambiguous, turning a product decision into a hidden label. Provenance fields should record source, policy version, author, language origin and whether the case was translated, because translated cases often lose ambiguity present in native phrasing.

### Dataset governance rules

- If a slice exceeds $10\%$ of traffic but holds under $5\%$ of cases, then rebalance before the next release gate.
- If raw agreement is high but $\kappa$ is low due to prevalence, then report rare-class precision and recall instead of retraining annotators blindly.
- If tuning gains exceed sealed-holdout gains by over two points, then freeze tuning against the main set and audit leakage paths.
- If a case's policy version is superseded, then quarantine it until relabelled, even when models still pass it.
- If any coverage cell lacks an owner and refresh date, then treat its cases as expired for gating purposes.

### Sources
- [Datasheets for Datasets](https://arxiv.org/abs/1803.09010)
- [Data Cards Playbook](https://github.com/PAIR-code/datacardsplaybook)

## Cheat sheet
- Golden = trusted labels + provenance + versioning; used for gating, not training.
- Build from failures first, then stratified production, experts, filtered synthetic.
- Coverage matrix: intent × modifier, quotas ∝ traffic × risk; audit against live traffic.
- Kappa < ~0.6 → fix rubric. Retire saturated cases; add failure cases continuously.
- Defend against training, prompt and selection contamination; keep a sealed holdout.

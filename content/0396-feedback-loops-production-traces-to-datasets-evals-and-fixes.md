---
title: Feedback loops: production traces to datasets, evals and fixes
group: 17 · Latest AI systems design
order: 396
---
# Feedback loops: production traces to datasets, evals and fixes

## Definition
A feedback loop is the closed cycle that converts production behaviour into improvement: capture traces and user signals, mine failures, label and cluster them, add representative cases to eval datasets, fix prompt/model/harness/tools, verify with regression gates, ship, and monitor whether the failure class actually declines in production. The loop's speed and fidelity determine how fast an AI product compounds quality instead of accumulating anecdotes.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| production traces  | --> | label + dataset    | --> | evals + fixes      |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- ship, measure again ----+
```

## Intuition
Every production failure is a free, perfectly realistic test case — if you can find it, label it and keep it from recurring. Teams without loops re-fix the same classes of bug quarterly and argue from screenshots. Teams with loops have a failure taxonomy, a growing regression suite, and evidence that each release reduced real user pain.

## How it works / Formal theory
Signal sources: explicit feedback (thumbs, ratings, complaints, support tickets), implicit outcomes (escalation, abandonment, retry/rephrase, task completion, downstream conversion), automated graders on sampled traces (judge scores, invariant violations), and anomaly detection on slice metrics. Mining: filter to likely failures (low judge score, negative signal, error spans), deduplicate and cluster by embedding or error taxonomy, sample representatives per cluster for human review.

Labelling and triage: assign failure class (retrieval miss, reasoning error, tool misuse, policy refusal error, format break, stale data, UX confusion), severity and owner. Convert confirmed failures into golden/regression cases with expected behaviour; add the class to shadow/online slice monitoring so recurrence is measured, not assumed.

Fix and verify: change prompt/model/harness/tool/data; gate on the regression suite including new cases; canary; then close the loop by checking the production rate of that failure class over the following window. A fix that passes evals but does not move the production class rate was fixing the test, not the problem.

Loop metrics: time from failure occurrence to detection, detection to regression case, case to shipped fix; percentage of production failure volume covered by known classes; recurrence rate of fixed classes. Watch for loop pathologies: feedback bias (only angry users rate), label leakage (training on eval cases), and Goodhart drift (optimising the mined metric while unmeasured quality decays) — countered with sealed holdouts and periodic broad human review of random traces.

```
loop: capture -> mine -> cluster -> label -> dataset -> fix -> gate -> canary -> verify class rate
health: coverage = failure volume in known classes / total failure volume
```

## Worked example
Hypothetical: a travel-planning assistant receives 300k sessions/week. Judge grading on a 2% stratified sample plus thumbs-down mining yields ~4,000 candidate failures/week; clustering finds the top class is "ignores stated budget constraint" (18% of failures), followed by "hallucinated hotel amenities" (11%). Human review of 60 representatives confirms both; 80 new regression cases are added with budget/amenity checks (deterministic where possible: stated budget vs recommended price). Fixes: structured constraint extraction into state, amenity claims grounded to retrieved property data with citation requirement. Gate passes; canary shows budget-violation rate in production falling from 3.1% to 0.9% of sessions over two weeks, amenity complaints down 55%. Loop time failure-to-fix: 9 days, down from an ad-hoc baseline of ~6 weeks. The taxonomy dashboard now tracks 23 classes covering 81% of failure volume.

## Comparisons & trade-offs
| Signal | Volume | Precision | Latency | Bias |
|---|---|---|---|---|
| Explicit user feedback | Low | High | Fast | Negativity, self-selection |
| Implicit outcomes | High | Medium | Fast | Confounded by UX/pricing |
| Judge on sampled traces | Tunable | Medium–high | Hours | Judge blind spots |
| Support tickets | Low | Very high | Slow | Severe cases only |
| Random human review | Low | High | Slow | Cost-limited |

## Failure modes & traps
- Collecting feedback with no triage owner; the loop is a suggestion box, not a system.
- Adding every failure as a case without clustering/dedup, bloating suites with duplicates of one bug.
- Fixing to the mined cases and declaring victory without checking production class rates.
- Training/fine-tuning on eval cases mined from production, destroying their measurement value.
- Only mining explicit complaints, missing silent failures where users simply leave.
- Taxonomy rot: classes so broad ("bad answer") that no fix can be assigned or verified.

## Interview follow-ups
**Q: Design the loop for a new agent feature?** A: Trace capture with version stamps, sampled judging + outcome signals, failure mining/clustering, weekly triage into regression cases, gated fixes, production class-rate verification.
**Q: How do you prioritise failure classes?** A: Volume × severity × fixability; a rare catastrophic class can outrank a common annoyance.
**Q: Loop health metrics?** A: Detection/fix lead times, taxonomy coverage of failure volume, recurrence rate, eval-to-production correlation.
**Q: Feedback is sparse and biased?** A: Lean on implicit outcomes and sampled judging; use explicit feedback for discovery, not rate estimation.
**Q: Preventing Goodhart drift?** A: Sealed holdout sets, random-trace human review, outcome metrics alongside judge metrics.

## Deep dive — derivations, edge cases and decision rules

### The loop is a funnel with yields

Each stage of a feedback loop discards most of what enters it, and the yields multiply. If production produces $F$ failures weekly, mining surfaces a fraction $m$ as candidates, clustering and review confirm a fraction $c$, and each confirmed class becomes regression cases at rate $g$, then new protective coverage per week is proportional to $F\cdot m\cdot c\cdot g$. Improving the weakest yield beats polishing the strongest: doubling judge sampling cannot help if triage review is the bottleneck and candidates expire unexamined. Labelling budget allocation has a similar derivation. To estimate failure-class rates across strata with different variances and review costs, Neyman-style allocation sends reviewers where $\sigma_h/\sqrt{\text{cost}_h}$ is largest, not evenly across clusters.

$$n_h \propto \frac{N_h\,\sigma_h}{\sqrt{\text{cost}_h}},\qquad \text{coverage}=\frac{\text{failure volume in known classes}}{\text{total failure volume}}.$$

Consider a hypothetical shopping assistant with 2.4 million sessions weekly and a 7% failure rate, about 168,000 failures. Explicit thumbs-down arrive on 0.6% of sessions, roughly 14,400 signals, skewed toward price complaints. Judge grading on a 1% stratified sample yields 24,000 grades and about 1,680 detected failures. Clustering those finds that wrong-size recommendations form 22% of sampled failures, while stale inventory forms 9% but carries higher severity because users reach checkout before discovering it. Reviewing 40 representatives per top cluster confirms both classes; 120 regression cases are built, half deterministic checks on size attributes and stock timestamps. After fixes, wrong-size rate falls from 1.54% to 0.61% of sessions over three weeks. Sensitivity matters in interpretation: at 24,000 weekly grades, a class comprising 1% of failures appears about 17 times, so its estimated share carries roughly $\pm24\%$ relative uncertainty; ranking small classes week to week is mostly noise-chasing.

Recurrence verification needs its own sample maths. To confirm a class dropped from 0.9% to 0.6% of sessions using judged samples, each period needs on the order of 13,000 graded sessions for conventional power, which the 1% sample supplies in under a week; confirming a drop from 0.20% to 0.15% needs roughly 110,000 grades per period, over a month. Rare-class fixes therefore verify slowly unless deterministic detectors replace judging for that class.

Pathologies are structural. Mining only negative feedback teaches the system to appease complainers while silent abandonment grows. Adding mined cases to fine-tuning data contaminates the regression suite. Clusters formed on embeddings merge distinct causes with similar wording, assigning one owner to three bugs. Fixes verified on the same cases that motivated them overfit; a sealed holdout drawn from later production traffic is the honest check. Taxonomy classes defined by symptoms rather than causes cannot be closed, because no single change moves them.

Decision rules keep the funnel honest. If candidate volume exceeds review capacity for two consecutive cycles, then raise mining precision thresholds instead of letting the queue age. If a class is high severity but rare, then build a deterministic detector or oversample its stratum rather than waiting for random grades. If eval pass rate improves while the production class rate does not move within its verification window, then reopen the class and suspect case overfitting. If a cluster's representatives disagree on root cause during review, then split the class before writing cases. If loop coverage stalls below half of failure volume, then invest in signal breadth, such as implicit outcomes, before adding more judges.

Ownership latency often dominates technical latency in the loop. A class detected in one day but waiting three weeks for an owner has a detection-to-fix time set by org design, not tooling. Measure queue age per class alongside volume, and cap work in progress so triage assigns a named owner or explicitly parks a class with a review date. If parked classes accumulate beyond a set fraction of failure volume, then the taxonomy is documenting neglect rather than driving improvement, and leadership should either staff the fixes or narrow the product promise.

### Sources
- [OpenAI Evals framework repository](https://github.com/openai/evals)
- [OpenTelemetry GenAI semantic conventions repository](https://github.com/open-telemetry/semantic-conventions-genai)

## Cheat sheet
- Loop: capture → mine → cluster → label → regression cases → fix → gate → verify in production.
- Combine explicit, implicit, judge and ticket signals; each covers different blindness.
- Failure taxonomy with owners; prioritise volume × severity.
- A fix is done when the production class rate falls, not when evals pass.
- Guard against feedback bias, eval contamination and Goodhart drift.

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

## Cheat sheet
- Loop: capture → mine → cluster → label → regression cases → fix → gate → verify in production.
- Combine explicit, implicit, judge and ticket signals; each covers different blindness.
- Failure taxonomy with owners; prioritise volume × severity.
- A fix is done when the production class rate falls, not when evals pass.
- Guard against feedback bias, eval contamination and Goodhart drift.

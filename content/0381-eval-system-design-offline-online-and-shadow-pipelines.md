---
title: Eval system design: offline, online and shadow pipelines
group: 17 · Latest AI systems design
order: 381
---
# Eval system design: offline, online and shadow pipelines

## Definition
An eval system is the pipeline that measures whether an AI feature meets quality, safety, latency and cost targets before and after release. Offline evaluation runs a candidate prompt, model or harness against a fixed dataset with known expected behaviour. Online evaluation scores live production traffic, usually sampled, against rubrics, user signals or delayed outcomes. Shadow evaluation sends a copy of live inputs to a candidate that users never see, so its outputs can be compared with the incumbent on identical requests. The three modes answer different questions: offline asks "did we regress on known cases?", shadow asks "how would the candidate behave on today's real distribution?", online asks "are users actually getting good outcomes now?"

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| datasets/traces    |     | offline + online   |     | shadow pipeline    |
|                    | --> | eval               | --> |                    |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- gate / rollback ----+
```

## Intuition
Treat evals as a data pipeline, not a notebook. Inputs arrive from datasets and production traces; graders transform them into scores; scores aggregate into release decisions and alerts. Like any pipeline it needs sampling policy, schema versioning, idempotent reruns, backpressure when graders are slow, and a cost budget per run. A single accuracy number without slice breakdowns, sample size and grader identity is operationally useless.

## How it works / Formal theory
Components: (1) dataset store with immutable versions and splits; (2) runner that executes the system under test with pinned prompt/model/harness versions and records raw outputs; (3) graders — deterministic checks (exact match, schema validity, tool-call arguments), model judges, and human labels; (4) results store keyed by run id, case id and grader version; (5) analysis layer computing aggregates with confidence intervals; (6) gates that block promotion.

For a pass-rate metric, uncertainty is binomial:

```
p_hat = passes / n
SE = sqrt(p_hat * (1 - p_hat) / n)
95% CI ≈ p_hat ± 1.96 * SE
```

At n=400 and p=0.9, SE≈1.5%, so a 1-point "improvement" is noise. Paired comparison on identical cases (shadow or offline A/B) is far more sensitive: use McNemar's test or a paired bootstrap on per-case score differences, because case difficulty cancels out.

Sampling online traffic must be stratified, not uniform: oversample rare but high-risk slices (refunds, medical terms, non-English, long contexts) and reweight when reporting population estimates. Deterministic graders run on 100% of traffic cheaply; judge graders run on a sample sized by the detection target. To detect a drop from 92% to 90% pass rate with 80% power you need roughly 3,200 graded samples per arm — that number, multiplied by judge cost, sets the sampling rate.

Shadow mode needs traffic mirroring with PII handling, side-effect suppression (candidate tool calls must be stubbed or read-only), and a divergence report: agreement rate, cases where candidate wins/loses per judge, latency and token deltas.

## Worked example
Hypothetical: a support copilot handles 200,000 conversations/day. Offline suite: 1,200 golden cases, run on every prompt change; candidate pass rate 91.2% vs incumbent 90.4%, paired bootstrap CI for the difference [+0.1, +1.5] points — a real but small gain. Shadow: 5% of live traffic (10,000/day) mirrored for 3 days; judge prefers candidate in 54% of disagreements, but candidate p95 latency is 6.8s vs 4.9s and tokens/task up 18%. Online after a 10% canary: thumbs-down rate 2.1% vs 2.3% control, escalation rate unchanged. Decision: ship with a latency fix queued, because quality gain is consistent across all three modes while cost/latency regressions are bounded and monitored. Total eval spend: offline runs $40/day, shadow judging 30,000 cases at $0.01 = $300, online judging 2% sample = $40/day.

## Comparisons & trade-offs
| Mode | Distribution | Ground truth | Latency of signal | Main risk |
|---|---|---|---|---|
| Offline | Frozen, curated | Known labels | Minutes | Stale, unrepresentative |
| Shadow | Live, real | Judge/incumbent only | Hours | No user outcome; side effects |
| Online canary | Live, real | User behaviour + judges | Hours–days | Real users see regressions |
| Online scoring (no canary) | Live | Judges, delayed labels | Hours | Detects drift, cannot attribute cause |

## Failure modes & traps
- Grader drift: upgrading the judge model silently moves every score; pin judge version and re-baseline.
- Leakage: golden cases copied from prompts or few-shot examples inflate offline scores.
- Slice blindness: aggregate improves while a small high-value slice collapses; always report worst slices.
- Shadow side effects: candidate actually sending emails or writing records during mirroring.
- Sampling bias: grading only completed conversations misses abandonment, the strongest negative signal.
- Metric gaming: optimising judge-pleasing verbosity while task success falls; keep an outcome metric in the loop.

## Interview follow-ups
**Q: How large must the offline set be?** A: Size it from the smallest regression you must catch. Detecting a 2-point drop near 90% pass needs ~1,500–3,000 paired cases; below ~400 cases only gross breakage is visible, so use it as a smoke suite plus shadow for sensitivity.
**Q: Judge and users disagree — who wins?** A: Users, for release decisions; then fix the judge rubric using the disagreeing cases as calibration data. Track judge–human agreement as its own metric.
**Q: How do you eval a non-deterministic agent?** A: Run k trials per case and report pass@k and pass^k (all k succeed); the gap measures reliability, which matters more than best-case success.
**Q: What do you do when evals pass but complaints rise?** A: Assume distribution shift or a missing slice; mine complaints into new golden cases, check online slice metrics, and add the failure class to shadow divergence review.
**Q: Cost of evals is exploding?** A: Tier graders — deterministic first, small judge for screening, large judge only on disagreements and high-risk slices; cache graded outputs by content hash.

## Cheat sheet
- Offline = regression on known cases; shadow = candidate on live inputs, no user impact; online = real outcomes.
- Report n, CI and slices with every score; paired tests beat unpaired for candidate comparison.
- Pin dataset, prompt, model, harness and judge versions per run; results are immutable.
- Stratify online sampling toward risk; reweight for population estimates.
- Suppress side effects in shadow; mirror with PII controls.

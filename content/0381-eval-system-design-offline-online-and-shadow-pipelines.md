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

## Deep dive — derivations, edge cases and decision rules

### Paired variance is the real sample-size lever

For two systems scored on the same cases, define $d_i\in\{-1,0,1\}$ as candidate minus incumbent outcome. The estimated difference is $\bar d$, with standard error approximately $\sqrt{\mathrm{Var}(d)/n}$. When systems agree on most cases, $\mathrm{Var}(d)$ is driven by discordant pairs. If discordance is $q=0.08$ and the true difference is small, $\mathrm{Var}(d)\approx q$, so

$$
SE(\bar d)\approx\sqrt{\frac{0.08}{n}}.
$$

At $n=2{,}000$, $SE\approx0.63$ percentage points; at $n=500$, it doubles to $1.26$ points. This explains why shadow traffic on identical inputs can detect effects that a larger unpaired online sample cannot, provided graders are stable. Online sequential monitoring introduces a different derivation: repeatedly checking a fixed-horizon $p<0.05$ rule inflates false alarms. Alpha-spending or always-valid confidence sequences allocate error budget across looks, trading slightly wider intervals for the freedom to monitor continuously. Capacity also couples modes together. Shadow mirroring duplicates inference, so a candidate with $1.4\times$ token use mirrored at $10\%$ of traffic adds about $14\%$ to serving token load before judging begins. Eval design is therefore partly a load-shedding problem: sampling rate, grader tier and mirror fraction must fit inside production headroom.

### Code-review assistant across three modes

Suppose a hypothetical code-review assistant handles 90,000 pull requests monthly. Offline, 1,800 labelled reviews show candidate acceptance improving from $71.0\%$ to $73.2\%$, with $9\%$ discordant cases. The paired standard error is about $\sqrt{0.09/1800}=0.71$ points, so the $2.2$-point gain has an approximate $95\%$ interval of $0.8$ to $3.6$ points. Shadow mode mirrors $6\%$ of live pull requests for two weeks, roughly 2,520 cases, but only $55\%$ have a clear maintainer outcome within the observation window, leaving about 1,386 usable labels and widening uncertainty despite larger raw volume. Sensitivity to label delay is decisive: extending the window to capture $80\%$ outcomes raises usable cases to about 2,016 and cuts standard error by roughly $17\%$, at the cost of slower decisions. Online canary at $5\%$ exposure then measures comment dismissal and time-to-merge, outcomes shadow cannot observe because maintainers never saw candidate comments. If dismissal rises from $18\%$ to $20\%$ on 4,500 canary reviews, the unpaired standard error of the difference is near $1.1$ points, so the signal is suggestive rather than conclusive. The correct response is to extend canary or enrich labels, not to declare victory from offline data alone.

### Blind spots by mode

Offline suites reward behaviours represented in fixtures, such as small diffs, while production contains generated files, binary changes and monorepo-scale patches. Shadow evaluation cannot measure user adaptation: developers may write worse descriptions if they expect the assistant to compensate. Online metrics confound quality with exposure, because senior reviewers may receive harder pull requests and dismiss more comments regardless of candidate. Grader prompts can leak into candidate prompts during development, inflating agreement. Delayed outcomes create censoring bias when fast-merged changes are labelled sooner than contentious ones. Each mode needs a named blind spot and a compensating check, rather than a generic claim of triangulation.

### Promotion rules

- If the paired offline interval includes a regression worse than one point, then shadow volume must increase before any canary.
- If usable shadow labels fall below $60\%$ of mirrored cases, then fix outcome capture before interpreting candidate differences.
- If mirrored candidate load would consume over half of production token headroom, then reduce mirror fraction and stratify by risk.
- If online dismissal worsens by more than two points with an interval excluding zero, then halt rollout even when offline scores improve.
- If graders, datasets or prompts change mid-comparison, then restart the affected comparison under a new run identity.

Run identity should bind dataset, candidate, grader and environment versions into one immutable key. Without that binding, teams compare numbers produced by different rulers and argue about phantom regressions. Result stores should retain per-case outputs, not only aggregates, because slice discovery and paired analysis both depend on case-level joins long after the run finishes.

### Sources
- [Holistic Evaluation of Language Models](https://arxiv.org/abs/2211.09110)
- [OpenAI Evals framework](https://github.com/openai/evals)

## Cheat sheet
- Offline = regression on known cases; shadow = candidate on live inputs, no user impact; online = real outcomes.
- Report n, CI and slices with every score; paired tests beat unpaired for candidate comparison.
- Pin dataset, prompt, model, harness and judge versions per run; results are immutable.
- Stratify online sampling toward risk; reweight for population estimates.
- Suppress side effects in shadow; mirror with PII controls.

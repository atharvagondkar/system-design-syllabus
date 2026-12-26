---
title: LLM-as-judge: calibration, bias and judge economics
group: 17 · Latest AI systems design
order: 383
---
# LLM-as-judge: calibration, bias and judge economics

## Definition
LLM-as-judge is using a language model to grade outputs — assigning scores, pass/fail, or pairwise preferences — according to a rubric, instead of or alongside human annotation and deterministic checks. It is an evaluation instrument with its own error characteristics: calibration is measuring how well judge verdicts track human verdicts; bias is systematic distortion (position, verbosity, self-preference, style); judge economics is the cost/latency/accuracy trade-off of judge choice, sampling and cascading.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| candidate outputs  |     | LLM judge          |     | scores + rationale |
|                    | --> | (calibrated)       | --> |                    |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- human audit sample ----+
```

## Intuition
A judge is a noisy sensor, not an oracle. Used well, it converts expensive human judgement into a cheap, fast approximation whose error you have measured. Used naively, it manufactures precise-looking numbers that encode the judge's tastes — longer, more confident, markdown-heavy answers — rather than user value.

## How it works / Formal theory
Judge designs: pointwise scoring (1–5 per criterion), binary pass/fail per criterion, pairwise comparison (A vs B, with order swapped to cancel position bias), and reference-guided grading (judge sees a gold answer or extracted facts). Binary criteria with explicit definitions usually calibrate better than holistic 1–10 scores, which compress into 7–9 and drift.

Calibration protocol: build a human-labelled calibration set (200–500 cases, dual-annotated), run the judge, and report agreement, Cohen's kappa, and per-class precision/recall — especially false-pass rate, since passing bad output is usually costlier than failing good output. Re-calibrate on every judge model, prompt or rubric change; treat judge version as part of the metric definition.

Known biases and mitigations:
- Position bias in pairwise: run both orders, count only consistent wins or average.
- Verbosity bias: rubric explicitly states length is not quality; include length-controlled calibration cases.
- Self-preference: models favour their own family's outputs; use a judge from a different family than the system under test where possible.
- Sycophancy/format bias: confident tone and bullet lists score higher; strip formatting or instruct against it, and test with adversarial calibration cases.
- Leniency drift: judge passes borderline cases; anchor with few-shot examples of clear fails.

Economics: judge cost per case ≈ input tokens (rubric + case + output, often 1.5–4k) × price + output tokens. Cascading cuts cost: deterministic checks first, small judge screens, large judge only for disagreements, low-confidence or high-risk slices. Caching by hash of (output, rubric version) avoids re-grading identical outputs across runs.

```
cost_per_1000_graded = 1000 * (tok_in * p_in + tok_out * p_out)
effective_sample_needed grows as judge accuracy falls:
  observed diff ≈ true diff * (sensitivity + specificity - 1)
```

That last relation matters: a judge with 85% sensitivity and 85% specificity shrinks observed differences by 30%, so you need ~2x the samples to detect the same true effect.

## Worked example
Hypothetical: grading support answers. Calibration on 400 human-labelled cases: large judge agrees 88%, kappa 0.74, false-pass 6%; small judge agrees 81%, kappa 0.58, false-pass 11%. Costs: large $0.018/case, small $0.002/case. Production grading of 20,000 cases/day with the large judge = $360/day. Cascade: small judge grades all; the 18% it marks fail or borderline go to the large judge → 20,000×0.002 + 3,600×0.018 ≈ $105/day, with agreement to large-only of 97% on an audit sample. Pairwise prompt comparison uses order-swapped judging; raw win rate 56% becomes 53% after swap-consistency filtering — the honest number reported to the team.

## Comparisons & trade-offs
| Grader | Cost/case | Speed | Consistency | Weakness |
|---|---|---|---|---|
| Deterministic checks | ~0 | Instant | Perfect | Only verifiable properties |
| Small judge | $0.001–0.005 | Fast | Medium | Nuance, false passes |
| Large judge | $0.01–0.05 | Seconds | Higher | Cost, still biased |
| Human expert | $0.50–5 | Hours–days | Variable | Throughput, drift |
| User outcomes | ~0 marginal | Delayed | Real | Sparse, confounded |

## Failure modes & traps
- Grading with the same model family being evaluated, inflating scores via self-preference.
- Rubric with undefined adjectives ("helpful", "high quality") — judge invents its own standard per call.
- Reporting judge scores to two decimals while calibration kappa is 0.5.
- Judge sees the system prompt or candidate identity and anchors on it.
- Optimising the product against the judge until outputs are judge-pleasing but user-hostile (Goodhart).
- Silent judge model upgrade by the provider shifting baselines mid-quarter.

## Interview follow-ups
**Q: Pointwise or pairwise?** A: Pairwise is more sensitive for comparing two candidates; pointwise/binary criteria suit absolute gating and slice monitoring. Many teams gate on binary criteria and rank with pairwise.
**Q: How do you validate a judge?** A: Human calibration set, agreement + kappa + false-pass rate per slice, bias probes (order swap, length padding, formatting changes), re-validation on any judge change.
**Q: Judge says quality rose, users say it fell?** A: Trust users; mine disagreement cases, they usually reveal a rubric gap (e.g. correctness weighted below tone). Fix rubric, re-calibrate, backfill.
**Q: Can the judge grade its own reasoning traces?** A: Only with care — it shares blind spots; prefer outcome checks and cross-family judging for agent traces.
**Q: How much judging is enough online?** A: Size from detection target and judge accuracy shrinkage; stratify toward high-risk slices rather than uniform sampling.

## Cheat sheet
- Judge = measured noisy sensor; calibration set + kappa + false-pass rate before trusting scores.
- Binary criteria beat holistic 1–10; anchor with fail examples; pin judge version.
- Swap order in pairwise; watch verbosity, position, self-preference biases.
- Cascade deterministic → small → large judge; cache by content hash.
- Imperfect judge shrinks observed effects: budget more samples.

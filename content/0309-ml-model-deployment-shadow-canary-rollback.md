---
title: ML model deployment: shadow, canary, rollback
group: 15 · AI/ML system design
order: 309
---
# ML model deployment: shadow, canary, rollback

## Definition
ML model deployment is the controlled promotion of a trained artefact into production serving, using shadow mode (score live traffic without acting), canary releases (act on a small traffic slice), and automated rollback when guardrail metrics regress. It differs from ordinary software deployment because behaviour depends on data distribution: a model can pass every unit test and still degrade because inputs drifted, features broke, or training data no longer matches reality. Versioning therefore covers model, features, preprocessing, and decision thresholds as one unit.

## Intuition
Shipping a model is like promoting a new employee from shadowing, to handling a few customers supervised, to full duty — with a manager watching error rates and empowered to pull them back instantly. Shadow mode answers "what would it have done?"; canary answers "what happens when it actually does it?", including feedback effects shadow cannot see, such as recommendations changing user behaviour.

## Diagram

```
[New model] --> [Shadow: score 100%, act 0%] --> [Canary 1->5->25->100%]
        gates: errors, p99, score drift (PSI), business guardrails
```

## How it works / Formal theory
The registry stores immutable artefacts with lineage: dataset hash, code, hyperparameters, eval report. Serving options: embedded library in the app, a model server (Triton, TorchServe, TF Serving) behind gRPC/HTTP, or batch scoring writing predictions to a store. Online budgets are strict, so quantisation (fp16/int8), distillation, and graph optimisation (ONNX/TensorRT) are deployment steps, verified not to change outputs beyond tolerance.

Promotion gates combine offline and online evidence:

```
shadow: score 100% traffic, act on 0%; compare distributions, disagreement rate
canary: 1% -> 5% -> 25% -> 50% -> 100%, minimum dwell + sample size per step
rollback: error rate, p99 latency, score PSI > 0.2, business guardrail breach
PSI = Σ (actual% - expected%) · ln(actual% / expected%)
```

Sample-size discipline matters: detecting a 0.5% conversion change at 80% power can require hundreds of thousands of users per arm, so canary steps are sized by the gating metric, not round percentages alone. Feature pipelines deploy with the model: a new feature must be backfilled, dual-written, and validated for training-serving consistency before the consuming model canaries. Rollback must be a config flip to the previous artefact, rehearsed, with data compatibility checked — a model that wrote new-format state may not roll back cleanly. Drift monitoring continues after rollout: input distributions, prediction distribution, and delayed outcomes, with alerts tied to retraining triggers.

Serving topology shapes deployment risk: a model embedded in the application binary couples model rollback to app release, while a separate model service allows independent promotion but adds a network hop and a new failure domain. Batch-size and concurrency tuning (dynamic batching windows of a few milliseconds on GPU servers) often matters more than model architecture for p99 latency. Cost guardrails belong in the gate set too: a model doubling GPU spend for a 0.1% metric gain may fail the business case even if it passes quality gates. Documentation — model card, intended use, known limitations, owner, retraining cadence — is part of the artefact, because the next engineer debugging a 3 a.m. regression needs lineage, not folklore.

## Worked example
Hypothetical: ranking model v42 shadows 48 hours on 4,000 QPS; top-10 disagreement with v41 is 18%, score PSI 0.04, added latency 3 ms p99 — acceptable. Canary at 1% (≈40 QPS) for 6 hours shows no error or latency regression; 5% for a day gives enough sessions to detect a 1% watch-time change; watch time +0.8%, hide-rate flat. Promotion continues 50% then 100% over two days. Three weeks later a content-mix shift pushes PSI to 0.25 and watch time dips; the retraining trigger fires early and v43 enters shadow. Rollback drill: flipping to v41 is one config change, 90 seconds propagation, tested quarterly.

## Comparisons & trade-offs
| Strategy | Proves | Blind spot | Cost |
|---|---|---|---|
| Offline eval only | holdout quality | shift, feedback effects | lowest |
| Shadow | live inputs, latency, disagreement | no user response | double inference |
| Canary | real outcomes on a slice | slow for small effects | experiment infra |
| Blue-green | instant switch/rollback | abrupt full-traffic risk | double fleet |
| Batch scoring | simple, cheap | stale predictions | storage, freshness lag |
| Flagged thresholds | policy tuning without redeploy | model unchanged | governance discipline |

## Failure modes & traps
Training-serving skew from a feature reimplemented in serving code is the classic silent killer; share feature definitions. Canarying 1% for ten minutes and declaring victory ignores sample size and day-of-week effects. Shadow logging never compared is theatre. Rolling back the model but not its thresholds or feature version creates an untested combination. Quantising without output-parity checks changes borderline decisions. No owner for drift alerts means degradation is discovered by users or finance, weeks late.

## Interview follow-ups
**Q: Shadow great, canary drops — why?** A: Feedback effects: acting on predictions changes user behaviour and downstream systems in ways shadow cannot observe.
**Q: How long should a canary run?** A: Until the gating metric has statistical power and a full traffic cycle (often 24h+) is covered, whichever is longer.
**Q: What exactly gets versioned?** A: Weights, preprocessing, feature list/versions, thresholds, eval report — promoted and rolled back as one bundle.
**Q: Accurate but too slow?** A: Quantise, distil, prune features, cache predictions, score offline, or tier: cheap model first, expensive on uncertain cases.
**Q: When retrain?** A: On schedule plus drift/outcome triggers, whichever fires first, through the same gates.

## Cheat sheet
- Shadow (act 0%) → canary 1/5/25/50/100% with dwell + power-based sample sizes.
- PSI > 0.2 on scores/features = investigate; rollback is a rehearsed config flip.
- Version model + features + preprocessing + thresholds together.
- Quantisation/distillation verified for output parity before canary.
- Monitor inputs, predictions, delayed outcomes after full rollout.

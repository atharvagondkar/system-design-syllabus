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

## Deep dive — derivations, edge cases and decision rules

### Canary duration is a power calculation
Detecting a change in a binary metric from $p$ to $p+\delta$ with two-sided $\alpha=0.05$ and $80\%$ power requires approximately, per arm:

$$n\approx\frac{(1.96+0.84)^2\,2p(1-p)}{\delta^2}$$

The inverse-square dependence on $\delta$ is unforgiving. For conversion $p=0.10$ and $\delta=0.002$ (a $2\%$ relative change), $n\approx353{,}000$ users per arm. Halving the detectable effect to $\delta=0.001$ quadruples the requirement to about $1.41$ million per arm. A $1\%$ canary on a service with $2$ million eligible users/day therefore needs roughly $18$ days to power that comparison if the control is similarly sized, far beyond typical dwell times. Teams consequently gate early canary steps on high-frequency guardrails — errors, latency, score distribution, obvious business harm — and reserve subtle outcome detection for larger ramps or longer experiments. Sequential monitoring also inflates false alarms if dashboards are checked continuously without alpha spending or always-valid intervals.

### Credit-limit model, varying traffic share
Suppose a hypothetical lender tests a new credit-limit model affecting approval rate $p=0.62$. It wants to detect $\delta=0.005$, half a percentage point, because small approval shifts change revenue materially. Required sample per arm is about $(2.8)^2\times2\times0.62\times0.38/0.005^2\approx148{,}000$ applicants. With $90{,}000$ applications/day, a $5\%$ canary yields $4{,}500$ treated applicants/day, needing roughly $33$ days for that sensitivity, while a $25\%$ ramp yields $22{,}500$/day and reaches the sample in about $6.6$ days. Sensitivity cuts the other way for harm detection: a catastrophic $5$-point approval collapse, $\delta=0.05$, needs only about $1{,}480$ per arm, detectable within hours at $5\%$. The rational schedule is therefore asymmetric — move quickly past tiny shares once gross harm is excluded, then dwell at a share large enough to measure the effect that matters. Shadow mode cannot substitute here because applicants respond to actual limits, changing utilisation and repayment behaviour.

### Promotion failures beyond model quality
A canary may receive unrepresentative traffic if routing hashes on user ID but the model affects sessions, devices, or households. Feature backfills can leak future information into offline validation while online features remain sparse. Quantisation can flip decisions near thresholds even when average score error looks tiny, concentrating harm on borderline applicants. Rollback may fail if the new model wrote features, embeddings, or state in a format the old model misreads. Shadow traffic doubles inference cost and can itself overload shared GPU capacity, degrading the production model it is meant to protect. Delayed outcomes create false confidence: fraud, churn, or repayment effects may appear weeks after full rollout. Alert fatigue matters too; if drift alarms fire weekly without action, a real regression will be ignored.

### Ramp rules based on detectable harm
If a canary step cannot detect the minimum important effect within its dwell time, then label it a safety check, not evidence of improvement. If error rate or p99 latency breaches its guardrail for two consecutive windows, then roll back automatically without waiting for outcome metrics. If score PSI exceeds $0.2$ or a key feature missing-rate doubles, then pause the ramp and diagnose before increasing share. If decisions near a threshold flip for more than $1\%$ of users after quantisation, then require parity analysis on that borderline band. If rollback has not been rehearsed with current feature and state formats, then do not exceed $5\%$ traffic. If outcomes mature after $30$ days, then keep a long-term holdout or staggered regional rollout so delayed harm remains measurable. If shadow inference would consume over $30\%$ of serving headroom, then sample shadow traffic instead of mirroring all of it.

Experiment assignment must remain stable through the outcome window. Re-randomising users daily dilutes treatment effects and can expose the same person to conflicting limits, prices, or recommendations. Consistent hashing on the unit of analysis, with assignment logged beside outcomes, preserves interpretability when delayed metrics finally arrive for review.

### Sources
- [Argo Rollouts documentation](https://argoproj.github.io/rollouts/)
- [TensorFlow Serving guide](https://www.tensorflow.org/tfx/guide/serving)

## Cheat sheet
- Shadow (act 0%) → canary 1/5/25/50/100% with dwell + power-based sample sizes.
- PSI > 0.2 on scores/features = investigate; rollback is a rehearsed config flip.
- Version model + features + preprocessing + thresholds together.
- Quantisation/distillation verified for output parity before canary.
- Monitor inputs, predictions, delayed outcomes after full rollout.

---
title: Experimentation data pipelines and metric computation
group: 14 · Data engineering for systems
order: 286
---
# Experimentation data pipelines and metric computation

> 14.2 Serving data & ML features · Priority P2

## Definition

Experimentation pipelines turn assignment and event data into trustworthy experiment readouts: who was exposed to which variant, what they did afterwards, and whether metric differences are real. Core components are exposure logging, identity-consistent joins between assignments and events, metric computation with correct statistical units, variance reduction (CUPED and relatives), and guardrail monitoring. The pipeline's job is to make the statistics valid — most experiment failures are data failures wearing a lab coat.

## Intuition

An A/B test is a measurement instrument. Randomisation creates comparable groups only if assignment is logged faithfully, exposure is defined consistently, and metrics are computed over the randomised unit without contamination. The intuition: every pipeline shortcut — joining on the wrong key, counting pre-exposure events, peeking without correction — quietly breaks the causal claim the experiment exists to make.

## Diagram

```
[Assignment + exposure log] --> [Metric computation per unit]
                                      |
                                      v
                        [Effect + CI + SRM + guardrails readout]
```

## How it works / Formal theory

Flow: assignment service randomises by stable unit (user, account, device) with deterministic hashing (hash(unit, experiment_salt) mod buckets) so assignment is consistent without storage; **exposure events** log when a unit actually encounters the treatment; event streams join to exposures on unit + time window; metric layer aggregates per unit, then compares arms. Statistical essentials:

```
effect = mean_treatment - mean_control (per randomised unit)
SE ~= sqrt(var_t/n_t + var_c/n_c);  MDE scales as ~ 2.8 x SE for 80% power
sample ratio mismatch: chi-square test on arm sizes vs expected split
CUPED: Y_adj = Y - theta x (X_pre - mean X_pre); var reduction = rho^2
  rho = corr(pre-period metric, experiment metric); rho=0.7 -> ~49% var cut
```

CUPED uses pre-experiment covariate X to soak up variance, shrinking required sample size or duration — with the covariate measured strictly before assignment to avoid bias. Guardrail metrics (latency, crash rate, revenue per user) run alongside primary metrics with alerting thresholds. Sequential monitoring needs alpha-spending or always-valid methods; naive daily peeking at p<0.05 inflates false positives severalfold. Interference (network effects, shared inventory) violates unit independence and pushes design toward cluster randomisation or geo experiments. Metric definitions live in a governed layer (semantic/metrics layer) so every experiment computes "conversion" identically.

## Worked example

Hypothetical: checkout redesign test, baseline conversion 4.0%, traffic 200k users/day split 50/50. Detecting a +2% relative lift (4.00% → 4.08%) at 80% power needs, per arm, roughly n ≈ 16 × p(1−p) / δ² with δ=0.0008: ≈ 16 × 0.0384 / 6.4e-7 ≈ 960k users per arm — about 10 days. CUPED with pre-period purchase propensity at ρ=0.6 cuts variance 36%, reducing duration to ~6.5 days. Pipeline checks before readout: SRM chi-square p-value healthy (split 50.02/49.98), exposure logging rate equal across arms, no pre-exposure metric leakage, guardrails (payment error rate, p95 latency) flat. Result reported as effect with confidence interval, not a naked p-value, plus segment sanity checks that were pre-registered rather than fished.

## Comparisons & trade-offs

| Choice | Pros | Cons | Notes |
| --- | --- | --- | --- |
| User-level randomisation | Clean stats, high power | Needs stable identity | Default |
| Session/device-level | More units | Contamination across sessions | Only if effect is session-local |
| Cluster/geo randomisation | Handles interference | Far fewer units, low power | Marketplaces, network effects |
| CUPED variance reduction | Shorter tests | Needs pre-period data | Standard at scale |
| Fixed-horizon analysis | Simple, valid | Slow decisions | Pair with sequential methods |
| Switchback experiments | Time-based units | Carryover effects | Pricing, dispatch systems |

## Failure modes & traps

- **Sample ratio mismatch** from assignment or logging bugs invalidating the test; SRM check is a hard gate, not a warning.
- **Exposure definition drift**: counting assigned-but-never-exposed users dilutes effect; counting post-treatment-selected subsets biases it. Intention-to-treat vs per-protocol must be deliberate.
- **Peeking and optional stopping** inflating false positives; use sequential boundaries or fixed horizons.
- **Metric leakage**: events before exposure, or covariates measured after assignment, contaminating CUPED and outcomes.
- **Identity joins**: user logs in mid-experiment, device-to-user stitching merges arms; randomise on the most stable unit available.
- **Novelty/primacy effects**: short tests measuring reaction to change, not steady state; duration should cover weekly cycles.
- **Multiple comparisons** across dozens of metrics/segments guaranteeing false wins; pre-register primary metric, correct or discount the rest.

## Interview follow-ups

**Q: SRM detected — what do you do?** A: Stop, do not read results; debug assignment/logging pipeline (redirects, bot filtering, exposure loss by arm); rerun after fix. SRM means randomisation is broken.
**Q: How does CUPED work and when does it fail?** A: Regress outcome on pre-period covariate, analyse residuals; fails if covariate is post-treatment or weakly correlated (little gain, no bias if pre-period).
**Q: Marketplace experiment with interference?** A: Cluster by geo or switchback by time; accept lower power, model carryover, lengthen duration.
**Q: Stakeholder wants daily significance checks.** A: Offer sequential testing with alpha spending or always-valid confidence intervals; explain peeking inflation quantitatively.
**Q: Primary metric flat, guardrail down 0.5%. Ship?** A: Pre-agreed guardrail thresholds decide; quantify trade in common units (revenue) and escalate rather than rationalising post hoc.

## Deep dive — derivations, edge cases and decision rules

CUPED's variance reduction is a one-line optimisation. For outcome $Y$ and pre-period covariate $X$, the adjusted metric $Y - \theta(X - \bar{X})$ has variance $\mathrm{Var}(Y) - 2\theta\,\mathrm{Cov}(X,Y) + \theta^2\mathrm{Var}(X)$, a quadratic in $\theta$ minimised at $\theta^{*} = \mathrm{Cov}(X,Y)/\mathrm{Var}(X)$. Substituting back gives residual variance $\mathrm{Var}(Y)(1-\rho^2)$, so the gain depends only on correlation, and because $X$ is pre-treatment its mean is equal across arms in expectation, leaving the effect estimate unbiased. Sample size then follows from the standard error: to detect effect $\delta$ with two-sided $\alpha = 0.05$ and 80% power requires $\delta \approx 2.8 \times \mathrm{SE}$, and since $\mathrm{SE}$ falls as $1/\sqrt{n}$, halving the detectable effect quadruples required traffic. Ratio metrics such as revenue per session need the delta method, because numerator and denominator both vary per unit and treating sessions as independent understates variance when users contribute many sessions.

$$
\theta^{*} = \frac{\mathrm{Cov}(X,Y)}{\mathrm{Var}(X)}, \qquad \mathrm{Var}(Y_{\text{adj}}) = \mathrm{Var}(Y)(1-\rho^2), \qquad n_{\text{per arm}} \approx \frac{2 \times 2.8^2 \, \sigma^2}{\delta^2}
$$

The pipeline implication is that pre-period data is an asset with a shelf life: covariate windows must end before assignment, identity must join pre-period and experiment records on the same unit, and new users with no pre-period history need a defined treatment — typically $X$ set to the mean, contributing no adjustment — whose share dilutes the effective $\rho$ for the whole experiment.

**Second example (hypothetical).** A pricing-page test measures revenue per user over 14 days, mean 12 units of currency, standard deviation $\sigma = 60$, with 90,000 users per arm available. The standard error of the difference is $\sqrt{2 \times 60^2 / 90{,}000} \approx 0.283$, so the minimum detectable effect at 80% power is about $2.8 \times 0.283 \approx 0.79$, roughly 6.6% of the mean — too coarse for a change expected to move revenue 2%. CUPED with pre-period revenue at $\rho = 0.5$ cuts variance by 25%, reducing MDE to about 0.69; still not enough. Sensitivity check: doubling traffic to 180,000 per arm divides MDE by $\sqrt{2}$, to about 0.49 with CUPED; halving $\sigma$ through a better metric definition — trimming extreme whales under a pre-registered rule — halves MDE outright, which is why metric variance engineering often beats waiting for traffic. If $\rho$ were 0.8 instead of 0.5, variance falls 64% and MDE reaches about 0.47 at the original traffic, showing covariate quality is worth more than marginal runtime.

Edge cases beyond SRM and peeking: segment-level SRM hidden inside a healthy overall split, where assignment works globally but a platform-specific logging bug skews one segment; covariate missingness that is not random, because users with pre-period data are systematically more engaged, so adjustment quality differs across the population; ratio metrics whose denominator is itself affected by treatment, making the estimand ambiguous rather than merely noisy; interference dilution, where control users benefit from treatment through shared inventory or social effects and the measured effect understates the rollout effect; overlapping experiments in shared layers, where interaction effects contaminate both readouts unless layers enforce mutual exclusion; and differential logging delay by arm, for example a treatment that ships in a new app version whose events arrive later, biasing early readouts toward control.

Decision rules: if expected effect is below MDE at available traffic, then redesign the metric, covariate, or duration before launching, because an underpowered test produces an ambiguous null, not evidence of no effect. If $\rho$ is under about 0.3, then CUPED gains under 9% variance and simpler analysis may be preferable, because complexity should pay rent. If the randomised unit and analysis unit differ, then aggregate to the randomised unit or use cluster-robust errors, because session-level analysis of user-randomised tests fabricates precision. If stakeholders need daily decisions, then use sequential methods with alpha spending, because uncorrected peeking converts a 5% false-positive rate into several times that. If interference is plausible, then choose cluster, geo, or switchback designs despite lower power, because a precise estimate of the wrong quantity is worse than an imprecise estimate of the right one.

### Sources

- [Deng et al. — Improving the sensitivity of online controlled experiments by utilizing pre-experiment data (CUPED)](https://www.exp-platform.com/Documents/2013-02-CUPED-ImprovingSensitivityOfControlledExperiments.pdf)
- [Microsoft Experimentation Platform — research and resources](https://exp-platform.com/)

## Cheat sheet

- Randomise on stable unit, hash-based assignment, log exposure faithfully.
- Analyse per randomised unit; report effect + CI; MDE maths before launching.
- SRM chi-square gate; exposure parity; no pre-exposure leakage.
- CUPED: variance cut ≈ ρ² using pre-period covariate only.
- Guardrails with thresholds; sequential methods if peeking.
- Interference → cluster/geo/switchback designs; metric definitions governed centrally.

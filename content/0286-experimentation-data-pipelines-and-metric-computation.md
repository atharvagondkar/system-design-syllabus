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

## Cheat sheet

- Randomise on stable unit, hash-based assignment, log exposure faithfully.
- Analyse per randomised unit; report effect + CI; MDE maths before launching.
- SRM chi-square gate; exposure parity; no pre-exposure leakage.
- CUPED: variance cut ≈ ρ² using pre-period covariate only.
- Guardrails with thresholds; sequential methods if peeking.
- Interference → cluster/geo/switchback designs; metric definitions governed centrally.

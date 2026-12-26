---
title: A/B testing infrastructure design
group: 12 · Observability
order: 247
---
# A/B testing infrastructure design

## Definition
A/B testing infrastructure is the system that assigns users (or tenants, devices, sessions) to experiment variants consistently, records exposures and outcomes, and computes trustworthy effect estimates. Its components: an assignment service (deterministic hashing into buckets, mutually exclusive layers to prevent experiment interference), exposure/outcome event pipelines, a metrics/statistics layer (pre-registered primary metric, guardrails, sample-ratio-mismatch checks, sequential-testing corrections), and governance (experiment registry, review, ramp schedules). The hard part is not splitting traffic — it is ensuring the numbers mean what decision-makers think they mean.

## Intuition
An experiment is a measurement instrument. If assignment is biased, exposure logging drops events, or analysts peek and stop early, the instrument lies with statistical confidence. Infrastructure exists to make the honest path the easy path: consistent bucketing, automatic SRM checks, pre-registered metrics, and power calculations before launch rather than storytelling after.

## Diagram

```
[Users] --hash(user_id)--> [Control] / [Treatment]
        |  pre-registered metric + MDE + duration
        v
[Exposure log] --> [Analysis: effect, CI, SRM check, guardrails]
```

## How it works / Formal theory
**Assignment.** Deterministic hashing of experiment key + unit ID into buckets (e.g. 10,000 buckets), sticky for the experiment duration. Choose the randomisation unit to match the metric and interference structure: user for consumer features, tenant/account for B2B (users within a tenant contaminate each other), session only when carryover is impossible. Layers/domains partition bucket space so experiments in the same layer are mutually exclusive, while independent layers can overlap — the Google/Booking-style layered architecture that lets hundreds of experiments run concurrently. Ramp schedules (1% → 10% → 50%) with holdout groups for long-term effects where needed.

**Instrumentation.** Exposure event fired when the user actually encounters the variant (not merely assigned), with experiment/variant/unit/timestamp; outcome events joined by unit. Pipeline must be loss-aware: dropped exposures biased by variant (e.g. slower variant times out logging) invalidate results. Identity resolution across devices/logged-out states is a perennial source of dilution.

**Statistics.** Pre-register primary metric, minimum detectable effect (MDE), and duration from a power calculation. For a binary metric with baseline rate p, per-arm sample for two-sided α=0.05, power 80% is approximately:

```
n per arm ≈ 16 * p(1-p) / MDE^2        [rough rule for small effects]
```

Baseline conversion 10%, MDE 0.5 percentage points (5% relative): n ≈ 16×0.09/0.000025 ≈ 57,600 per arm. At 20,000 eligible users/day split evenly, that is ~6 days — and must cover full weekly cycles. Peeking with fixed-horizon tests inflates false positives; use sequential methods (always-valid p-values, group-sequential boundaries) if early stopping is desired. Variance reduction (CUPED using pre-experiment covariates) can cut required sample materially. Guardrail metrics (latency, error rate, revenue per user, unsubscribe) monitored with alert thresholds. Sample-ratio mismatch (SRM) check: observed split vs intended via chi-square; SRM means assignment/logging is broken and results are void until explained.

**Decision hygiene.** Ship criteria defined in advance; segment analysis treated as exploratory (multiple-comparison correction); novelty/primacy effects considered for UI changes; results recorded in the registry including nulls, so the organisation learns base rates instead of re-running forgotten experiments.

## Worked example
Hypothetical: testing a new checkout layout, baseline conversion 8%, traffic 100,000 eligible users/day. Product wants to detect a 2% relative lift (8.00% → 8.16%, MDE 0.16 pp). Sample per arm ≈ 16×0.08×0.92/0.0016² ≈ 460,000 — over 9 days at 50/50 split, spanning two weekends. Options: accept a larger MDE (4% relative → ~115,000/arm, ~2.3 days but still run a full week for day-of-week effects), use CUPED with pre-period conversion covariate for perhaps 20–40% variance reduction, or test on a higher-traffic surface. The infrastructure's job is surfacing this trade-off before launch. During the run, SRM check passes (50.1/49.9), guardrails flat; result +1.1% relative, p=0.21 — correctly reported as inconclusive, not 'trending positive', and the registry records it so the next team does not re-litigate.

## Comparisons & trade-offs
| Design choice | Options | Trade-off |
|---|---|---|
| Randomisation unit | User / tenant / session / geo | Contamination vs sample size vs realism |
| Bucketing | Hash buckets + layers | Consistent assignment, controlled overlap |
| Analysis | Fixed-horizon vs sequential | Simplicity vs safe early stopping |
| Variance reduction | CUPED, stratification | Smaller samples, more pipeline complexity |
| Rollout | Ramp + holdout | Safety and long-term measurement vs speed |
| Metrics | Primary + guardrails pre-registered | Decision clarity vs exploratory freedom |

## Failure modes & traps
- **Peeking and stopping at first p<0.05**, inflating false positives several-fold.
- **Ignoring SRM**: a 48/52 split when 50/50 was intended means broken assignment/logging; results are invalid.
- **Randomising users when tenants share the experience** (B2B contamination), diluting or biasing effects.
- **Exposure logged at assignment**, not at actual encounter, diluting effects toward zero.
- **Underpowered tests** launched without MDE/power maths, producing inconclusive noise dressed as insight.
- **Metric shopping** across dozens of unregistered metrics until one is significant.
- **Overlapping experiments** on the same surface without layers, interacting invisibly.

## Interview follow-ups
**Q: How long should a test run?** A: From the power calculation for the pre-registered MDE, rounded up to full weekly cycles, with sequential boundaries if early stopping is planned. 'Until significant' is not a duration.

**Q: What is SRM and what do you do when it fires?** A: Sample-ratio mismatch: observed arm sizes deviate from intended beyond chance. Stop trusting results, debug assignment, exposure logging, and eligibility filters; rerun after fixing.

**Q: Why layers for concurrent experiments?** A: Layers partition bucket space so experiments within a layer never overlap on the same user, while independent layers can. This prevents interaction effects while allowing many simultaneous tests.

**Q: CUPED in one paragraph?** A: Adjust each unit's outcome using its pre-experiment behaviour as a covariate, removing predictable variance. Same effect estimate, tighter confidence interval, smaller required sample.

**Q: User-level or tenant-level randomisation for B2B?** A: Tenant, if the feature is experienced or configured per tenant; user-level assignment contaminates arms within a tenant. The cost is fewer units and cluster-aware analysis.

## Cheat sheet
- Sticky hash bucketing; layers prevent experiment interference; unit matches contamination structure.
- Log exposure at encounter, not assignment; guardrails + SRM check on every experiment.
- `n/arm ≈ 16·p(1−p)/MDE²` (α=0.05, power 80%); pre-register metric, MDE, duration.
- No peeking with fixed-horizon tests — use sequential methods for early stopping.
- CUPED variance reduction; full weekly cycles; record null results in the registry.

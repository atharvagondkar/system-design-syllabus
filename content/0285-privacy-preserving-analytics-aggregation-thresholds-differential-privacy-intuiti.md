---
title: Privacy-preserving analytics: aggregation thresholds, differential privacy intuition
group: 14 · Data engineering for systems
order: 285
---
# Privacy-preserving analytics: aggregation thresholds, differential privacy intuition

> 14.2 Serving data & ML features · Priority P2

## Definition

Privacy-preserving analytics extracts aggregate insight from personal data without exposing individuals. The toolbox runs from simple aggregation thresholds (suppress groups smaller than k), through k-anonymity and related de-identification models, to differential privacy (DP): a mathematical guarantee that adding or removing one person's data changes any output's probability by at most a bounded factor e^ε. The design problem is balancing analytical utility against re-identification risk, under legal regimes such as GDPR that treat pseudonymised data as still personal.

## Intuition

Aggregates feel anonymous but leak: a group of one is a person; two overlapping aggregates can be differenced to isolate someone; "anonymous" datasets get re-identified by joining quasi-identifiers (ZIP + birthdate + gender famously identified most of a population in Sweeney's work). Thresholds raise the bar crudely. Differential privacy changes the question from "is this output anonymous?" to "how much could this output change if one person vanished?" — and adds calibrated noise to bound that influence.

## Diagram

```
[Raw microdata] --> [Aggregation threshold / k-anonymity / DP noise]
                                  |
                                  v
                        [Published aggregates]  epsilon is the guarantee
```

## How it works / Formal theory

**Aggregation thresholds**: suppress cells with count < k (commonly 5–25 depending on sensitivity); beware complementary suppression — publishing total and all-but-one subgroup reveals the suppressed cell by subtraction. **k-anonymity**: each record is indistinguishable from at least k−1 others on quasi-identifiers, via generalisation/suppression; weaknesses include homogeneity attacks (all k share the sensitive value) addressed by l-diversity and t-closeness. **Differential privacy**: mechanism M is ε-DP if for neighbouring datasets D, D′ differing in one person, and any output set S:

```
Pr[M(D) in S] <= e^epsilon x Pr[M(D') in S]
Laplace mechanism: answer + noise ~ Laplace(scale = sensitivity / epsilon)
count query sensitivity = 1 -> noise scale 1/epsilon; epsilon=1 => std ~1.4
composition: k queries at epsilon each cost k*epsilon total (basic composition)
```

ε is the privacy budget: smaller is safer and noisier; values around 0.1–1 per release are strict, larger values (used by some industry deployments) are weaker and debated. Noise magnitude is independent of dataset size, so DP works beautifully for large populations and destroys small-group statistics — the same place thresholds suppress. Production systems (census disclosure avoidance, Apple/Google telemetry with local DP, DP-SQL layers) add budget accounting across queries, contribution bounding (cap one user's influence), and careful handling of joins and filters that raise sensitivity.

## Worked example

Hypothetical: product analytics dashboard shows daily active users by city. Small cities have 3 users; publishing exact counts lets an attacker who knows two users' activity infer the third. Threshold design: suppress cities below 25 users, roll them into region totals — simple, but trend breaks when a city crosses the threshold. DP design: add Laplace noise with ε = 0.5 per daily release; noise std ≈ 2.8 users. For a city with 10,000 users that is 0.03% error — invisible. For the 3-user city, the noisy count is meaningless, which is precisely the protection; the UI shows "insufficient data" below a noisy-count floor. Budget: daily releases compose, so a year of ε=0.5 releases is a large total budget under basic composition — real deployments use stronger composition accounting (Rényi DP) and per-user contribution caps, and state the total honestly.

## Comparisons & trade-offs

| Method | Guarantee | Utility at scale | Weakness |
| --- | --- | --- | --- |
| Aggregation threshold | Heuristic | High for large groups | Differencing attacks |
| k-anonymity | Syntactic | Medium | Homogeneity, background knowledge |
| Central DP | Mathematical ε bound | High for large n | Budget composition, small groups |
| Local DP | Strongest (noise on device) | Lower, needs huge n | Error scales with population |
| Synthetic data (DP-trained) | Inherits DP if done right | Flexible analysis | Model fidelity, rare groups |

## Failure modes & traps

- **Differencing attacks** against thresholds: overlapping cohorts (all users vs all-but-one-team) isolate individuals; query auditing and cohort overlap rules required.
- **Releasing exact small cells** in one dashboard while protecting another; privacy is a property of the whole release surface.
- **ε theatre**: claiming differential privacy with ε = 50, which bounds almost nothing; the number is the guarantee.
- **Unbounded contributions**: one power user contributing 10,000 events raises sensitivity; cap per-user contribution before noise.
- **Noise reuse / seed leakage**: regenerating the same query to average out noise; answers must be consistent or budget-charged per query.
- **Pseudonymisation mistaken for anonymisation**: hashed IDs are reversible by dictionary attack and remain personal data legally.
- Forgetting auxiliary data: attackers join releases with public datasets; assume they will.

## Interview follow-ups

**Q: Thresholds vs DP for an internal dashboard?** A: Thresholds plus access control often suffice internally; DP earns its complexity for external releases, many overlapping queries, or sensitive attributes. State the threat model.
**Q: Why does DP fail for small groups?** A: Noise scale is fixed by sensitivity/ε while signal is tiny; relative error explodes — suppress or roll up small groups instead.
**Q: Explain ε to a product manager.** A: It bounds how much one person's presence can change any result; lower ε, stronger privacy, more noise. Budget is spent across queries like money.
**Q: How do you stop query-averaging attacks?** A: Deterministic noise per query fingerprint, budget accounting per analyst/dataset, and rate limits.
**Q: Local vs central DP?** A: Local noises on device — no trusted curator, much more error; central trusts the aggregator, far better utility. Choose by trust model.

## Cheat sheet

- Small groups leak; thresholds suppress, differencing attacks remain.
- DP: Pr ratio ≤ e^ε; Laplace noise scale = sensitivity/ε; budget composes across queries.
- Noise is size-independent: great for large populations, useless for tiny cells.
- Cap per-user contributions; audit overlapping cohorts; consistent answers.
- k-anonymity is syntactic and attackable; hashed IDs are not anonymous.
- State ε, threat model, and total budget — privacy claims need numbers.

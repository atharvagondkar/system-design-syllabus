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

## Deep dive — derivations, edge cases and decision rules

The Laplace mechanism's utility maths is exact and worth deriving. Noise with scale $b = \Delta/\epsilon$, where $\Delta$ is sensitivity, has variance $2b^2$, so a count query with $\Delta = 1$ released at $\epsilon$ carries standard deviation $\sqrt{2}/\epsilon$ regardless of population size. Relative error is therefore $\sqrt{2}/(\epsilon N)$ for a group of size $N$: privacy noise is a fixed absolute tax, trivial for large groups and ruinous for small ones, which is the quantitative reason thresholds and DP complement rather than replace each other. Contribution bounding enters through $\Delta$: if one person can contribute up to $C$ events to a count, sensitivity is $C$, not 1, and noise scale multiplies by $C$ unless contributions are capped before aggregation.

$$
\sigma_{\text{noise}} = \frac{\sqrt{2}\,\Delta}{\epsilon}, \qquad \text{relative error} \approx \frac{\sqrt{2}\,\Delta}{\epsilon N}, \qquad \epsilon_{\text{total}} = \sum_i \epsilon_i \ \text{(basic composition)}
$$

Composition is the budget constraint that makes DP a resource-allocation problem. Under basic composition, $k$ releases at $\epsilon$ each cost $k\epsilon$; advanced composition and Rényi DP accounting improve the dependence toward roughly $\sqrt{k}$ for small per-release $\epsilon$, at the price of a small failure probability $\delta$. Either way, a dashboard refreshed daily spends budget daily, so the design question is total budget over the dataset's life divided across releases, dimensions, and analysts — not the $\epsilon$ of any single chart.

**Second example (hypothetical).** A hospital network publishes monthly counts by diagnosis group and region, 12 releases a year, with a total budget of $\epsilon_{\text{total}} = 1.2$ under basic composition, hence $\epsilon = 0.1$ per release. Count noise then has $\sigma = \sqrt{2}/0.1 \approx 14.1$ patients. For a region-diagnosis cell of 4,000 patients that is 0.35% error, invisible; for a rare-diagnosis cell of 40 patients it is 35% error, and the honest output is suppression or roll-up to a larger region. Sensitivity check: halving the number of releases to six doubles per-release $\epsilon$ to 0.2 and halves noise to about 7 patients, buying utility with freshness; doubling cells by splitting regions finer halves typical $N$ while noise stays fixed, doubling relative error everywhere and pushing more cells under the suppression floor. If one patient can appear in up to 5 diagnosis groups and contributions are not capped, $\Delta = 5$ multiplies noise fivefold to about 71 patients, which would destroy even medium cells — contribution capping is not an implementation detail but the difference between usable and useless.

Edge cases beyond differencing and epsilon theatre: floating-point implementations of Laplace noise that leak exact values through low-order bits, a known class of DP implementation attacks requiring discrete noise mechanisms; negative noisy counts and post-processing choices, where clamping at zero is safe for privacy but biases small cells upward in expectation; applying the suppression threshold to the true count rather than the noisy count, which leaks whether the true value crossed the threshold; joins that multiply sensitivity, where one person joined against a dimension table contributes to many output cells; group privacy, where protecting a household of size $k$ weakens the guarantee to roughly $e^{k\epsilon}$; correlated records, such as family members in one dataset, violating the independence intuition behind per-person budgets; and budget resets by re-issuing the same dataset under a new name or analyst identity, which spends privacy twice while accounting once.

Decision rules: if typical cells are large ($N$ in the thousands) and releases are external or overlapping, then choose central DP with explicit budget accounting, because noise tax is negligible and the guarantee composes. If cells are small or the audience is internal with access control, then thresholds plus query auditing are proportionate, because DP noise would destroy the signal being protected. If per-person contributions are unbounded, then cap contributions before anything else, because sensitivity, not $\epsilon$, is silently setting noise scale. If releases repeat on a schedule, then allocate total budget across the schedule up front and prefer advanced composition accounting, because per-release $\epsilon$ quoted alone understates lifetime privacy loss. If a cell's relative error exceeds the decision threshold, then roll it up or suppress it, because publishing a number known to be mostly noise invites decisions on randomness.

### Sources

- [NIST SP 800-188 — de-identifying government datasets](https://www.nist.gov/publications/de-identifying-government-datasets-techniques-and-governance)
- [Dwork and Roth — The Algorithmic Foundations of Differential Privacy](https://www.cis.upenn.edu/~aaroth/Papers/privacybook.pdf)

## Cheat sheet

- Small groups leak; thresholds suppress, differencing attacks remain.
- DP: Pr ratio ≤ e^ε; Laplace noise scale = sensitivity/ε; budget composes across queries.
- Noise is size-independent: great for large populations, useless for tiny cells.
- Cap per-user contributions; audit overlapping cohorts; consistent answers.
- k-anonymity is syntactic and attackable; hashed IDs are not anonymous.
- State ε, threat model, and total budget — privacy claims need numbers.

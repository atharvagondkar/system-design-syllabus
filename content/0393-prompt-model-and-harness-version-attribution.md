---
title: Prompt, model and harness version attribution
group: 17 · Latest AI systems design
order: 393
---
# Prompt, model and harness version attribution

## Definition
Version attribution is stamping every AI execution — trace, eval result, cost record, user outcome — with the exact versions of all components that produced it: prompt template, model (requested and actually served), harness/agent framework code, tool definitions, retrieval index, guardrail policy, and decoding parameters. It makes behaviour changes attributable to causes, so regressions can be bisected and improvements can be credited rather than guessed at.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| prompt/model/harne |     | run attribution    |     | metrics by version |
| ss version         | --> |                    | --> |                    |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- rollback decision ----+
```

## Intuition
An AI feature is a composite artefact. When quality drops on Tuesday, the cause could be a prompt edit, a silent provider model update, a tool schema change, a re-indexed corpus, or a harness bug. Without version stamps on every record, incident response is archaeology. With them, it is a group-by query.

## How it works / Formal theory
Versioning discipline per component: prompts as code in version control with semantic-ish versions or content hashes; model identifiers pinned to dated snapshots where the provider offers them, recording both requested alias and served model string from the response; harness released as versioned artefacts (container digest or git SHA); tool schemas versioned, since renaming a parameter changes agent behaviour; retrieval index snapshots with build timestamps; guardrail policy versions; experiment/feature-flag assignments.

Attribution record attached to traces and eval runs:

```
run_record = {
  prompt_version, prompt_hash, model_requested, model_served,
  harness_version, tool_schema_version, index_snapshot,
  guardrail_policy, temperature, seed, experiment_arms,
  tenant_tier, feature
}
```

Analysis patterns: metric breakdown by each version dimension to spot step changes; change-point detection aligned with deploy markers; bisection by replaying failing traces against previous component versions (possible when inputs are recorded and tools are mockable). Deployment practice: change one component at a time where feasible, canary with version-segmented dashboards, and keep rollback units aligned with version stamps (roll back prompt without touching model).

Provider reality: aliases like "latest" move; even pinned snapshots can change serving infrastructure. Recording model_served plus periodic eval probes against production detects silent drift. Self-hosted models need weight artefact hashes and serving-engine versions (quantisation, kernel changes alter outputs numerically).

Storage: version fields are low-cardinality dimensions — index them; the full prompt text belongs in the prompt registry keyed by hash, not copied into every trace.

## Worked example
Hypothetical: escalation rate for a support agent rises from 11% to 14% over two days. Version breakdown shows the rise is confined to prompt v58 (rolled out to 50%) and, within v58, to model_served snapshot B, which the provider began serving mid-rollout. Prompt v57 on snapshot B is fine; v58 on snapshot A was fine. The interaction: v58's shorter instruction style plus snapshot B's stronger literalism makes the agent refuse borderline cases. Fix: pin the previous snapshot for this feature, revise v58 with explicit borderline examples, re-validate on the core eval suite against both snapshots, then unpin. Total diagnosis time with attribution: under an hour. The counterfactual — no version stamps — is days of arguing whether users, traffic mix or "the model" changed.

Attribution also enables controlled experimentation: canary and A/B assignments are version dimensions, so quality, latency and cost can be compared between arms with the same segmentation used for incidents. Retention matters too — version records must live at least as long as the metrics and audit trails they explain, otherwise old dashboards become uninterpretable. Where components change continuously (retrieval index), stamp snapshot ids at request time rather than assuming the current index explains a past answer; reproducibility of a single response depends on it.

## Comparisons & trade-offs
| Component | Version source | Change frequency | Silent-change risk |
|---|---|---|---|
| Prompt template | Git / prompt registry hash | High | Low if disciplined |
| Hosted model | Provider snapshot id | Medium | High with aliases |
| Harness code | Release artefact / SHA | Medium | Low |
| Tool schemas | Schema registry | Low–medium | Medium (server-side edits) |
| Retrieval index | Snapshot/build id | High (continuous) | Medium |
| Guardrail policy | Policy repo version | Low | Low |
| Decoding params | Config version | Low | Medium (defaults change) |

## Failure modes & traps
- Using mutable model aliases in production and discovering upgrades via user complaints.
- Prompt edits made in a web console with no version, review or rollback.
- Recording requested model but not served model, missing provider-side routing changes.
- Tool servers updating schemas/descriptions without notice, changing agent behaviour invisibly.
- Version stamps present in traces but not in eval results or cost records, breaking correlation.
- Changing prompt, model and index in one release, making attribution impossible even with stamps.

## Interview follow-ups
**Q: Quality dropped overnight, nothing deployed — first checks?** A: model_served distribution, index snapshot changes, tool schema versions, traffic mix by version dimensions; then eval probes vs baseline.
**Q: How do you version prompts?** A: In git/registry with hashes, review and CI eval gates; runtime stamps prompt_version + hash on every trace.
**Q: Provider forces a model migration?** A: Treat as a launch: deep eval suite, shadow comparison, canary with version-segmented metrics, rollback plan if snapshots remain available.
**Q: What belongs in the attribution record?** A: Prompt, model requested/served, harness, tool schema, index, guardrails, decoding params, experiment arms.
**Q: Replay-based bisection limits?** A: Non-determinism and live tool state; use recorded tool responses and multiple trials, treat results statistically.

## Deep dive — derivations, edge cases and decision rules

### Attribution is an experimental-design constraint

Version stamps only help if each version cell receives enough traffic to estimate its outcome rate. For a binary quality metric near $p$, the standard error in a cell of $n$ tasks is $\sqrt{p(1-p)/n}$. Comparing two cells therefore needs roughly

$$
n_{\text{per cell}}\approx
\frac{(z_{1-\alpha/2}+z_{1-\beta})^2\,[p_1(1-p_1)+p_2(1-p_2)]}{(p_1-p_2)^2}
$$

tasks per cell for a conventional two-sided test. This is why stamping seven dimensions is easy, while attributing an interaction among three of them is expensive: cells multiply, traffic fragments, and most combinations become anecdotes. The practical derivation is to decide in advance which dimensions are allowed to change together and which require staged rollouts so that the decisive cells fill quickly.

Imagine an insurance claims-extraction service processing 90,000 documents daily, with a 96% field-accuracy baseline. Detecting a fall to 94% with 80% power needs about 1,900 documents per compared cell, trivial at this volume. Detecting a subtler fall to 95.5% needs roughly 26,000 per cell. Now suppose a release changes the prompt, the retrieval index snapshot and a document-classifier tool schema simultaneously, split across four regions with unequal traffic. The smallest region contributes 6% of volume, or 5,400 documents daily, so a half-point regression confined there needs about five days to confirm statistically, even though every record is perfectly stamped. Sensitivity is brutal because required sample grows with $1/\Delta^2$: halving the effect size quadruples the wait. A staged rollout that changes the tool schema one day before the prompt converts an unidentifiable three-way interaction into two readable steps, at the cost of one extra release day.

Confounding is the deeper trap. Enterprise tenants may receive a new index first and also submit cleaner scans, making the index look better than it is; this is Simpson's paradox wearing version labels. Time is another confounder, because a provider snapshot change at noon coincides with a traffic-mix shift. Guardrail policy versions can change the measured success rate by refusing hard cases, improving accuracy while worsening completion. Retrieval indexes that update continuously need snapshot identifiers captured at request time, since reconstructing yesterday's corpus from today's index is impossible. Seeds do not rescue reproducibility when hosted serving is nondeterministic or tools read live state.

Replay bisection has limits worth quantifying. If a failing case passes on rerun with probability 30% because sampling varies, one replay proves little; ten replays estimate the pass rate only within about $\pm28$ percentage points at 95% confidence near the worst case. Treat replay as a small experiment with repeated trials and recorded tool responses, not as a deterministic debugger.

Rules can be stated sharply. If two components must change in one window, then stagger them by cohort or time so at least one clean contrast survives. If a version cell cannot reach the sample needed for the smallest regression worth paging on, then pool it deliberately or slow the rollout. If served-model distribution shifts without a deploy, then freeze prompt releases and run the probe suite before attributing anything to product changes. If a metric improves while refusal or escalation rates move the other way, then suspect denominator selection before celebrating quality.

Hash-based prompt identity deserves care because templates render differently per tenant. Stamping only the template version hides the fact that feature flags inject different instruction blocks, so two requests sharing a version can follow materially different instructions. Record both template version and a hash of the rendered static portion, excluding user content, to separate template changes from flag changes. If rendered-static hashes proliferate beyond a handful per version, then flag combinations are effectively unreviewed prompt variants and should be enumerated, tested and pruned like code paths rather than treated as configuration trivia.

### Sources
- [OpenTelemetry GenAI semantic conventions repository](https://github.com/open-telemetry/semantic-conventions-genai)
- [OpenInference semantic conventions specification](https://github.com/Arize-ai/openinference/blob/main/spec/semantic_conventions.md)

## Cheat sheet
- Stamp every trace/eval/cost record with prompt, model (requested+served), harness, tool, index, policy versions.
- Pin model snapshots; aliases move silently.
- One component change at a time; canary with version-segmented dashboards.
- Prompts as code: hash, review, gate, rollback independently.
- Attribution turns incidents into group-by queries and enables bisection.

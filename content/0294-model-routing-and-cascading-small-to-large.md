---
title: Model routing and cascading (small-to-large)
group: 15 · AI/ML system design
order: 294
---
# Model routing and cascading (small-to-large)

> 15.1 LLM inference serving · Priority P1

## Definition

Model routing directs each request to the cheapest model likely to satisfy it — small/fast models for simple tasks, large models for hard reasoning — while cascading tries a small model first and escalates to a larger one when confidence or quality checks fail. Routing may be rule-based (task type, prompt features), classifier-based (learned difficulty predictor), or cascade-based (verify-then-escalate). The goal is frontier quality where needed at a fraction of frontier cost and latency everywhere else.

## Intuition

Most traffic is easy: classification, extraction, short answers, formatting. Paying frontier prices for it is waste; sending hard problems to small models is quality failure. Routing is triage. The hard part is knowing difficulty before answering — or cheaply verifying the answer afterwards — without the router itself becoming the bottleneck or the quality ceiling.

## Diagram

```
[Request] --> [Router] --easy--> [Small model] --> [Answer]
                  \--hard/low confidence--> [Large model] --> [Answer]
```

## How it works / Formal theory

Router designs: **static rules** (endpoint/task/tenant tier), **learned router** trained on labelled difficulty or preference data (RouteLLM-style: predict which model wins), **cascade with verifier** (small model answers, confidence score/self-consistency/checker decides escalation), and **speculative cascades** where draft acceptance doubles as confidence. Economics:

```
expected cost = C_small + p_escalate x C_large   (+ router cost ~ negligible)
saving vs always-large = 1 - (C_small + p_e x C_large)/C_large
C_small = 0.05 x C_large, p_e = 0.2 -> cost 0.25 x C_large (75% saving)
quality constraint: error rate on non-escalated <= agreed budget per task
latency: cascade adds small-model latency to escalated path (tail cost)
```

Confidence signals: logprob margins, self-consistency across samples, verifier models, format/schema validation, retrieval-grounding checks. Calibration is everything: a router that escalates 80% saves nothing; one that escalates 5% but misses hard cases destroys trust. Per-route quality guardrails — sampled human/LLM evaluation, user feedback, task success metrics — monitor drift as traffic mix changes. Fallback chains also serve reliability: provider/model outage routes to alternates with known quality deltas.

## Worked example

Hypothetical: customer-support assistant, 1M requests/day. Task mix from logs: 60% FAQ/extraction (small model fine), 30% multi-step troubleshooting (mid model), 10% complex/escalated (frontier). Costs per request hypothetical: small $0.0004, mid $0.002, frontier $0.012. Always-frontier: $12,000/day. Routed: 600k×0.0004 + 300k×0.002 + 100k×0.012 = $240 + $600 + $1,200 = $2,040/day — 83% saving. Cascade refinement: mid model attempts some frontier-classified requests with verifier; 40% pass, shifting 40k requests from $0.012 to $0.002, saving another $400/day at cost of added latency on escalated path. Quality gate: weekly sampled eval per route; small-model route must hold ≥97% acceptable-answer rate or its share shrinks automatically. Latency also improves: median request now served by the fastest model.

## Comparisons & trade-offs

| Strategy | Cost saving | Quality risk | Latency | Complexity |
| --- | --- | --- | --- | --- |
| Static rules by task | Medium | Low if tasks separable | Best | Low |
| Learned router | High | Router errors | Good | Training data, drift |
| Cascade + verifier | Highest | Verifier false-accepts | Tail penalty | Verifier design |
| Always frontier | None | Lowest | Slowest | Trivial |
| Fine-tuned small specialist | High per task | Narrow scope | Best | Training pipeline |

## Failure modes & traps

- **Router quality ceiling**: misrouted hard requests fail silently; measure per-route quality, not just aggregate.
- **Confidence miscalibration**: small model confidently wrong on exactly the hard tail; verifier must be independent-ish, not the same model's self-assessment alone.
- **Distribution shift**: new product/feature changes task mix; router trained on old traffic misroutes until retrained — monitor escalation and quality by segment.
- **Latency tail from cascades**: escalated requests pay small + large latency; SLO accounting must include them.
- **Feedback loop bias**: training router only on routed outcomes (no counterfactual for unchosen model); periodic randomised exploration traffic fixes labels.
- **Inconsistent behaviour**: same user sees different model personalities across turns; session-level routing stickiness where coherence matters.

## Interview follow-ups

**Q: How do you know a request is hard before answering?** A: Task metadata, prompt features, learned difficulty classifier, or cascade verification after a cheap attempt; combine, and calibrate escalation rate against quality budget.
**Q: Verifier design for cascades?** A: Schema/format checks, retrieval grounding, self-consistency, small judge model; measure verifier false-accept rate explicitly — it caps cascade quality.
**Q: Router training data?** A: Preference/difficulty labels from human eval, LLM judges, and randomised exploration where both models answer and outcomes compare.
**Q: Quality regression after routing launch — diagnosis?** A: Per-route quality metrics, misroute analysis by segment, escalation-rate drift; roll back route shares via config.
**Q: Routing across providers too?** A: Yes — gateway abstracts providers, routes by cost/latency/quality/availability with eval-gated changes; see multi-provider gateway design.

## Operational notes

Governance keeps routing honest over time: route definitions live in versioned configuration, changes require eval evidence, and dashboards show quality, latency, and cost per route rather than blended averages. Periodic exploration traffic, where a sample of requests is answered by multiple models, refreshes router training labels and detects when a small model has quietly become good enough for a larger share. Without that exploration, routing tables fossilise around last year's model capabilities.

## Deep dive — derivations, edge cases and decision rules

Routing quality is governed by a confusion-matrix trade-off that can be derived before any system is built. Let fraction $h$ of traffic be genuinely hard, router sensitivity $Se$ the probability hard requests reach the large model, and specificity $Sp$ the probability easy requests stay on the small model. The fraction served by the large model is $h \cdot Se + (1-h)(1-Sp)$, while the quality-damaging fraction — hard requests stranded on the small model — is $h(1-Se)$. Cost and quality therefore move on different curves: improving specificity saves money linearly, but improving sensitivity protects the tail that users remember. With costs $C_S$ and $C_L$:

$$E[C] = C_S + \left[h \cdot Se + (1-h)(1-Sp)\right] C_L, \qquad \mathrm{hard\ miss\ rate} = h(1-Se)$$

When $h$ is small, say 0.1, even mediocre specificity wastes little because most traffic is easy and cheap either way; the binding constraint is sensitivity, since missing 20% of hard requests means 2% of all traffic gets a bad answer, concentrated in exactly the queries users judge the product by. Cascades change the error structure: the verifier's false-accept rate replaces router sensitivity as the quality ceiling, and false-rejects merely cost money. That asymmetry argues for verifiers tuned conservatively — escalate when unsure — because the two error types are not priced equally. It also explains why a learned router trained to predict preference can underperform a cascade on tail quality even at equal average cost: prediction errors and verification errors land on different requests.

Second quantified example (hypothetical): an internal coding assistant, 400,000 requests/day, hard fraction estimated at 18% from labelled samples. Small model costs a hypothetical $0.0011 per request, large $0.019. A learned router with $Se = 0.86$, $Sp = 0.78$ sends $0.18 \times 0.86 + 0.82 \times 0.22 \approx 0.335$ of traffic to the large model, so expected cost is about $0.0011 + 0.335 \times 0.019 \approx \$0.0075$ per request, roughly $2,990/day versus $7,600 always-large — a 61% saving. But hard-miss rate is $0.18 \times 0.14 \approx 2.5\%$ of all requests. Sensitivity check: if hard fraction doubles to 36% after a shift toward repository-level tasks, large-model share rises to about 0.45, daily cost to roughly $3,900, and hard misses double to about 5% — savings shrink while quality damage grows, the worst combination. If instead specificity improves to 0.92 through better features at the same sensitivity, large share falls to about 0.22 and cost to about $2,100/day with unchanged miss rate, showing feature quality on easy traffic is pure profit.

Edge cases beyond the usual list: multi-turn conversations change difficulty mid-session, so per-request routing can downgrade exactly when context made the task hard; session state must feed the router. Tool-using agents compound routing errors across steps, since one small-model mistake early poisons later large-model reasoning. Adversarial or simply verbose prompts can game difficulty features, pushing trivial requests to the expensive model as a cost-attack. Router latency and its own failure mode matter: a router outage that defaults everything to the large model is a cost incident, while defaulting to small is a quality incident, and the choice should be explicit per tier. Finally, small models improve faster than routing tables are revisited, so yesterday's hard class may be today's easy class, silently overpaying.

Decision rules: if hard fraction is small but miss cost is high, then optimise sensitivity and verifier conservatism over specificity, because tail quality dominates user trust. If easy traffic dominates and quality budget is measurable per route, then invest in router features and specificity, because that is where the money is. If a cheap verifier exists (schema, tests, grounding check), then prefer cascade over pure prediction, because verification errors are cheaper than prediction errors. If task mix shifts faster than router retraining, then use static task-based rules with monitored escalation, because a stale learned router fails silently. If per-route quality cannot be measured, then do not route aggressively at all, because unmeasured savings are usually unmeasured quality loss.

### Sources

- [RouteLLM: Learning to Route LLMs with Preference Data](https://arxiv.org/abs/2406.18665)
- [FrugalGPT: How to Use Large Language Models While Reducing Cost and Improving Performance](https://arxiv.org/abs/2305.05176)

## Cheat sheet

- Triage: cheap models for easy majority, frontier for hard tail.
- Expected cost = C_small + p_escalate × C_large; calibrate p against quality budget.
- Confidence from logprobs, consistency, verifiers — measure false-accepts.
- Per-route quality guardrails and drift monitoring; exploration traffic for labels.
- Cascade latency tail and session stickiness are design constraints.
- Savings of 70–90% are realistic when task mix is mostly easy — prove mix from logs.

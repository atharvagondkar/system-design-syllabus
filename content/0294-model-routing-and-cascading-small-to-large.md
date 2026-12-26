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

## Cheat sheet

- Triage: cheap models for easy majority, frontier for hard tail.
- Expected cost = C_small + p_escalate × C_large; calibrate p against quality budget.
- Confidence from logprobs, consistency, verifiers — measure false-accepts.
- Per-route quality guardrails and drift monitoring; exploration traffic for labels.
- Cascade latency tail and session stickiness are design constraints.
- Savings of 70–90% are realistic when task mix is mostly easy — prove mix from logs.

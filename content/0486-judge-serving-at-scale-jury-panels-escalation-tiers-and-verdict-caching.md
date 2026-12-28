---
title: 'Judge serving at scale: jury panels, escalation tiers and verdict caching'
group: 17 · Latest AI systems design
order: 486
---
# Judge serving at scale: jury panels, escalation tiers and verdict caching

> 17.4 Evaluation infrastructure · Priority high

## Definition

Judge serving is the production system that scores AI outputs with model-based graders — LLM-as-judge — at volume, with bounded cost, latency and bias. A single judge call is easy; a serving layer that grades millions of outputs for eval gates, production monitoring and human-review routing, while staying calibrated and auditable, is a system design problem in its own right.

The core mechanisms are jury panels (several judges, ideally from different model families, whose agreement or disagreement is itself a signal), escalation tiers (cheap judge first, stronger model or human only when needed), and verdict caching (reusing a verdict when the exact input, output and rubric recur). Together they trade a small amount of grading perfection for large gains in cost and reliability.

## Intuition

A single judge has known biases: it favours longer answers, its own model family's style, the first option in a pair, and confident phrasing. Serving one judge at scale industrialises those biases. A jury does not eliminate bias, but disagreement between independent judges is a measurable uncertainty signal — exactly the cases where a human or stronger model earns their cost. Agreement among diverse judges is much stronger evidence than one judge's confidence.

Escalation follows the same logic as confidence routing elsewhere: most outputs are clearly fine or clearly bad, and a cheap, fast judge settles them. The expensive resources — frontier models, human experts — should concentrate on the ambiguous tail. Caching exploits repetition: eval suites re-run identical cases, production traffic repeats common intents, and a verdict keyed correctly never needs recomputing.

## How it works / Formal framework

**Architecture.** A judge gateway receives grading requests (input, output, rubric id, priority) and checks the verdict cache. On a miss, a router selects a tier: tier 0 deterministic checks; tier 1 small fast judge; tier 2 jury of two or three mid-size judges from different families, run in parallel with randomised option order for pairwise tasks; tier 3 frontier judge or human queue. Structured output is enforced — reasoning then verdict in a fixed schema — and every verdict is stored with judge model, version, rubric hash and timestamp. A calibration service continuously compares judge verdicts against human-labelled gold samples and tracks agreement, drift and bias slices.

**Escalation rule.** Escalate when tier-1 confidence is low, jury members disagree, or the case is high-stakes regardless of score. If jury members agree with probability $p_a$ on typical traffic, expected cost per item is:

$$E[C] = C_1 + (1-p_a)\,C_{esc} + p_{human}\,C_{human}$$

Tuning thresholds moves cost between tiers; the design goal is a target error rate at minimum $E[C]$, measured against gold labels, not assumed.

**Capacity maths (hypothetical).** Suppose 2M gradings per day. Cache hit rate 35% leaves 1.3M judge evaluations. Tier 1 settles 80%; 20% escalate to a three-judge jury, and 2% reach humans. Judge calls: $1.3\text{M} + 0.26\text{M} \times 3 \approx 2.08\text{M}$ per day. At a hypothetical 1,500 tokens per call, that is about 3.1B tokens daily — clearly the budget driver, which is why tiering, caching and small distilled judges matter more than gateway engineering. Latency: synchronous paths (gating a user-visible output) need p95 under a few seconds, so jury parallelism and strict timeouts with graceful degradation to tier-1 verdicts; batch eval traffic can queue.

**Scaling 10x / 100x.** At 10x, shard by rubric and priority, add regional judge capacity, pre-warm caches for suite re-runs, and distil specialist small judges per rubric from jury verdicts. At 100x, most grading must be done by small owned models, with frontier judges reserved for calibration and disputes; sampling replaces exhaustive grading for monitoring, and cache hit rate becomes a first-class SLO.

## Diagram

```text
Grading request (input, output, rubric, priority)
        |
        v
Verdict cache --hit--> stored verdict + provenance
        | miss
        v
Tier 0 deterministic checks
        |
        v
Tier 1 small judge ---- confident ----> verdict
        | low confidence
        v
Tier 2 jury (2-3 families, parallel,
order-randomised) -- agree --> verdict
        | disagree / high stakes
        v
Tier 3 frontier judge or human queue
        |
        v
Verdict store + calibration vs gold labels
(drift, bias slices, agreement tracking)
```

## Worked example

Consider a hypothetical platform grading support-draft quality. All figures are illustrative. Initially one frontier judge grades everything: 500,000 gradings per day at high token cost, with known verbosity bias inflating scores for long drafts. The team introduces tiering: a small judge settles 82% of items, a two-family jury handles the rest, disagreements (6% of total) go to a frontier judge, and 0.8% reach human reviewers. Verdict caching absorbs suite re-runs, cutting calls a further 30%.

Measured against a 2,000-item human gold set, the tiered system matches the single frontier judge's agreement within half a point, while hypothetical grading cost falls by roughly 70%. The disagreement stream proves doubly valuable: it is both the human-review queue and a weekly source of rubric clarifications, because jury splits usually mark rubric ambiguity rather than model error. When one jury member's provider silently updates its model, calibration monitoring catches agreement dropping 4 points on that member and it is pinned back to the prior version.

## Comparisons & trade-offs

| Design | Accuracy / bias | Cost | Latency |
|---|---|---|---|
| Single frontier judge | Strong, but one family's biases | Highest | Moderate |
| Jury of diverse judges | Disagreement signal; bias diluted | 2–3x single mid judge | Parallel: similar to one call |
| Tiered escalation | Near-jury quality on ambiguous tail | Lowest for target error | Fast path very fast; tail slower |
| Verdict caching | Identical verdicts, full provenance | Saves repeat calls | Near-zero on hit |
| Human-only grading | Gold standard, still noisy | Prohibitive at volume | Hours to days |

| Platform layer | AWS | GCP | Azure |
|---|---|---|---|
| Judge gateway | API Gateway + ECS | Cloud Run / Apigee | API Management + Container Apps |
| Verdict cache | ElastiCache / DynamoDB | Memorystore / Firestore | Azure Cache for Redis / Cosmos DB |
| Judge models | Bedrock | Vertex AI | Azure OpenAI |
| Async grading queue | SQS | Pub/Sub | Service Bus |
| Calibration analytics | Athena / QuickSight | BigQuery | Synapse / Fabric |

## Failure modes & traps

Trap one: cache-key amnesia — keying on input and output but not rubric or judge version, so verdicts from a retired rubric silently persist. The key must include rubric hash, judge model and version, and grading parameters. Trap two: jury homogeneity — three judges from the same family agree with each other and share biases, producing confident, correlated error.

Further traps: uncalibrated confidence used for escalation thresholds; pairwise judging without order randomisation, baking in position bias; synchronous grading with no timeout, so judge latency becomes product latency; verdicts stored without provenance, making audits impossible; and calibration samples that are too easy, certifying judges that fail on hard slices. Judge drift after provider updates is a when, not an if — pin versions where possible and monitor agreement continuously.

## Interview follow-ups

**1. Why a jury instead of one strong judge?**
Diverse judges dilute family bias, and disagreement is an uncertainty signal that routes expensive review to ambiguous cases.

**2. How do you cut grading cost 10x without losing quality?**
Tiered escalation, verdict caching with full version keys, distilled specialist judges, deterministic checks first, sampling for monitoring.

**3. What belongs in the verdict cache key?**
Hashes of input, output and rubric, plus judge model, version and parameters — anything that could change the verdict.

**4. How do you detect judge drift?**
Continuous calibration against human gold samples, agreement and bias-slice tracking per judge, version pinning and alerts on agreement drops.

**5. Synchronous versus asynchronous grading?**
Synchronous only where a verdict gates a user-visible action, with timeouts and degradation; everything else queues as batch.

## Mastery check

- Draw the tiered architecture with cache, jury and human escalation.
- Compute expected cost per grading from tier probabilities.
- Specify cache keys and verdict provenance fields.
- Design calibration monitoring: gold sample, agreement metrics, drift alerts.
- State 10x and 100x scaling moves and the first bottleneck each.

## Sources

- Shubham Darokar, LinkedIn post on designing a trustworthy LLM judge: https://www.linkedin.com/posts/shubhamdarokar_generativeai-llm-agenticai-activity-7479386814219481089-p5FS
- Zheng et al., "Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena": https://arxiv.org/abs/2306.05685
- Anthropic, "Demystifying evals for AI agents": https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents

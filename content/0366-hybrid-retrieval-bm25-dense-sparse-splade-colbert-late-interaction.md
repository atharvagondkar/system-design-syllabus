---
title: Hybrid retrieval: BM25 + dense + sparse (SPLADE) + ColBERT late interaction
group: 17 · Latest AI systems design
order: 366
---
# Hybrid retrieval: BM25 + dense + sparse (SPLADE) + ColBERT late interaction

> 17.4 The RAG family: types & when each wins · Priority P0

## Why this matters

Hybrid retrieval: BM25 + dense + sparse (SPLADE) + ColBERT late interaction is a load-bearing topic: interviewers probe it because it separates memorised vocabulary from judgement about a real architecture decision. A strong answer connects the concept to scale, consistency, availability, cost and operability — in that order — and states the trade-off explicitly instead of listing features.

## Core intuition

Lexical, dense-vector, learned-sparse and late-interaction retrievers, fused with RRF or learned weights. Scaling angle: index size and query cost per method (ColBERT multi-vector storage), and when BM25 alone beats embeddings (exact terms, codes, names).

Think of it as a contract: inputs you control, outputs you promise, and the conditions under which the promise fails. If you cannot state all three, you do not yet own the topic.

## Deep dive

- **Learned-sparse and late-interaction retrievers, fused with RRF or learned weights. Scaling angle** — define it precisely, state when it applies, and name the failure mode when it is ignored.
- **Index size and query cost per method (ColBERT multi-vector storage), and when BM25 alone beats embeddings (exact terms** — define it precisely, state when it applies, and name the failure mode when it is ignored.
- **Codes, names)** — define it precisely, state when it applies, and name the failure mode when it is ignored.

## How to reason about it in an interview

1. **Clarify** — scope, users, scale, and the metric that defines success.
2. **Structure** — break Hybrid retrieval: BM25 + dense + sparse (SPLADE) + ColBERT late interaction into components or decision points before solving any of them.
3. **Quantify** — put rough numbers on scale, consistency, availability, cost and operability; labelled hypothetical numbers beat hand-waving.
4. **Decide** — pick an option, name what you are giving up, and state the evidence that would flip you.
5. **Guardrail** — failure modes, monitoring, rollback, and the human in the loop where one is needed.

## Worked example (hypothetical)

Suppose a team must apply Hybrid retrieval: BM25 + dense + sparse (SPLADE) + ColBERT late interaction under a fixed deadline with imperfect data. The winning move is rarely the most sophisticated option: it is the simplest version that (a) is measurable within one release cycle, (b) fails safely, and (c) leaves an upgrade path. State the baseline, the expected delta on the primary metric, the cost per unit of improvement, and the kill criterion before building. Numbers in an interview answer should be labelled as assumptions and sensitivity-checked: "if adoption is half my estimate, the decision still holds because...".

## Follow-up questions to expect

- How would you measure whether Hybrid retrieval: BM25 + dense + sparse (SPLADE) + ColBERT late interaction is working, and what is your guardrail metric?
- What breaks first at 10x scale, and what do you change then?
- What is the cheapest experiment that could prove your approach wrong?
- Where does a human need to stay in the loop, and what does that cost?
- How does this differ across AWS, Google Cloud and Azure if you had to deploy it tomorrow?

## Common traps

- Naming tools or frameworks instead of explaining the mechanism.
- Optimising one axis (scale) while silently wrecking another.
- No baseline: claiming improvement without stating "compared to what".
- Treating a demo result as production evidence; no eval, no monitoring, no rollback.

## Cheat sheet

| Question | One-line answer shape |
| --- | --- |
| What is it? | Problem, mechanism, boundary — in that order |
| Why now? | The metric or risk that changed |
| How measured? | Primary metric + guardrail + eval method |
| What breaks? | First failure at scale + mitigation |
| Trade-off? | What you gave up, and the flip condition |

## Mastery check

- Explain Hybrid retrieval: BM25 + dense + sparse (SPLADE) + ColBERT late interaction in 60 seconds without jargon, then again in 3 minutes with depth.
- Give one example where it is the wrong choice, and say what you would do instead.
- Sketch the measurement plan: metric, baseline, target, guardrail, review cadence.

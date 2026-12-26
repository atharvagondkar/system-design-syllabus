---
title: Agentic RAG: plan–search–observe loops with tools and sources
group: 17 · Latest AI systems design
order: 376
---
# Agentic RAG: plan–search–observe loops with tools and sources

> 17.4 The RAG family: types & when each wins · Priority P0

## Definition

**Agentic RAG** puts retrieval inside an agent loop: the model plans what to search, issues searches (and other tools — SQL, APIs, calculators, web), observes results, decides whether evidence suffices, reformulates, and repeats until it can answer with citations or must declare insufficiency. Unlike fixed-pipeline RAG, the retrieval strategy itself is decided at runtime, per question, by the model — including which sources to consult, in what order, and when to stop.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| agent plan         |     | search + observe   |     | tools + sources    |
|                    | --> | loop               | --> |                    |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- stop when grounded ----+
```

## Intuition

Fixed RAG assumes one retrieval suffices. Real research questions do not work that way: you search, learn the vocabulary of the domain, discover the key entity, search again with better terms, follow a citation, check a number in a database. Agentic RAG models that loop. The gain is adaptivity on complex questions; the costs are latency, token spend, unpredictability, and new failure modes — loops, source fixation, and confident synthesis over insufficient evidence. It is a routing decision: simple questions deserve fixed pipelines; complex ones earn the loop.

## How it works

**Loop structure:** plan (decompose question, choose sources) → act (search/tool calls, parallel where independent) → observe (results shaped, labelled by source) → assess (evidence sufficient? contradictions? gaps?) → repeat or answer. State carried across iterations: sub-questions with status, evidence collected with citations, searches already tried (to avoid repeats), budget spent.

**Source/tool design:** each source is a tool with a clear description — document search, web search, SQL, ticket system, calculator — with argument schemas and result shaping. Source quality signals (date, authority, tenant ACL) travel with results so the model can weigh evidence.

**Stopping rules:** evidence sufficiency criteria, maximum iterations/searches, token/dollar budget, deadline, and diminishing-returns detection (new searches returning already-seen sources). "Insufficient evidence" is a valid terminal answer with what was searched stated.

**Citation discipline:** evidence items carry stable IDs; the final answer cites IDs per claim; a verification pass can check claims against cited evidence before delivery.

```
state: subquestions[], evidence[{id, source, text}], tried_queries[], budget
loop: plan next search -> execute -> add evidence -> assess gaps
stop: sufficient evidence | budget/iterations exhausted | no new sources
answer: synthesise with per-claim citations to evidence IDs
```

**Routing:** classify question complexity upfront — factoid → fixed RAG; multi-hop/comparison/research → agentic loop with budget scaled to difficulty. Hybrid systems also escalate: fixed RAG first, agentic loop only if retrieval confidence is low.

## Worked example

Hypothetical: "Why did churn spike in March, and is it related to the pricing change?" Fixed RAG retrieves chunks mentioning churn and pricing and speculates. Agentic loop: searches churn reports (finds spike concentrated in one segment), queries the warehouse for churn by segment/week (exact numbers), searches pricing-change announcements and support tickets for that segment, finds a billing-error incident overlapping the spike, verifies dates align, then answers with citations distinguishing correlation evidence from the pricing hypothesis. Hypothetical cost: 7 searches + 2 SQL queries + synthesis ≈ 6× a fixed-RAG query in tokens and ~20 seconds latency. Routed only to complex analytical questions (say 15% of traffic), blended cost rises modestly while that slice's answer quality transforms.

## Comparisons & trade-offs

| Approach | Adaptivity | Latency/cost | Predictability | Best for |
|---|---|---|---|---|
| Fixed RAG pipeline | None | Low, stable | High | Factoid QA at volume |
| Advanced RAG (rewrite/rerank) | Predefined stages | Moderate | High | Production QA |
| Agentic RAG loop | Runtime planning | High, variable | Lower; needs budgets | Research, multi-hop, analysis |
| Deep-research agent | Extensive loop + report | Highest | Lowest | Open-ended investigations |
| Escalation hybrid | Fixed first, loop on low confidence | Blended | Moderate | Mixed traffic |

## Failure modes & traps

- **Loop without budget:** searches repeat, costs spiral; iteration/token/deadline caps enforced by harness.
- **Source fixation:** early results anchor later searches; require diverse sources and contradiction checks.
- **Evidence stuffing:** context fills with marginal chunks; shape and dedupe evidence, cap per sub-question.
- **Citation theatre:** citations attached to claims they do not support; per-claim verification pass.
- **Agentic everything:** routing factoids through a research loop destroys latency/cost; complexity routing is mandatory.
- **No insufficiency exit:** the loop must be allowed to conclude evidence does not exist.

## Interview follow-ups

**Q: Agentic versus advanced RAG?** A: Advanced adds fixed stages; agentic lets the model plan retrieval at runtime — adaptivity for complex questions, at variable cost and predictability.

**Q: How do you stop the loop?** A: Sufficiency criteria plus hard caps on iterations, tokens, and deadline; diminishing-returns detection; insufficiency as valid exit.

**Q: How are citations kept honest?** A: Evidence IDs from collection through synthesis, per-claim citation, verification pass before delivery.

**Q: Which questions get the loop?** A: Multi-hop, comparative, analytical — routed by complexity classification or escalated on low fixed-RAG confidence.

**Q: What state does the loop carry?** A: Sub-questions and status, labelled evidence, tried queries, budget spent — checkpointed for resume.

## Cheat sheet

- Plan → search → observe → assess → repeat or answer with citations.
- Sources as tools with quality/ACL metadata; evidence IDs end-to-end.
- Hard caps: iterations, tokens, deadline; insufficiency is a valid answer.
- Route by complexity; factoids stay on fixed pipelines.
- Dedupe evidence; check contradictions; verify claims against citations.
- Expect multiples of fixed-RAG cost on the agentic slice; blend by routing.

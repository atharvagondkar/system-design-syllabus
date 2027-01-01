---
title: 'Composing RAG patterns under a hard per-query cost cap: adaptive routing, hybrid retrieval, corrective gate and citation verification as one budgeted architecture (AWS/GCP/Azure)'
group: 17 · Latest AI systems design
order: 541
---
# Composing RAG patterns under a hard per-query cost cap: adaptive routing, hybrid retrieval, corrective gate and citation verification as one budgeted architecture (AWS/GCP/Azure)

> AI system design · patterns are components with prices, not a menu to pick one from

## Definition

**Pattern composition under a hard per-query cost cap** is the architecture
discipline of treating every RAG pattern — adaptive routing, hybrid
retrieval, a corrective (CRAG-style) evidence gate, Self-RAG-style claim
critique, agentic multi-step search, GraphRAG traversal, memory, citation
verification — as a *component with a measured price and a measured quality
delta*, then assembling, per query class, the cheapest composition that
clears a quality floor without breaching a hard dollar cap per query (and a
latency SLO). The cap is an optimisation constraint, not a monthly budget
alert: the system decides *before and during* the query which components it
can afford, degrades in a priced order when it cannot afford all of them,
and abstains or escalates rather than silently overspending or silently
answering from bad evidence.

This page is only the composition and the cap. Each component is already
taught separately — link, don't re-teach:
[RAG taxonomy and decision table](0365-rag-taxonomy-naive-advanced-modular-and-the-decision-table.html),
[Hybrid retrieval: BM25, dense, SPLADE, ColBERT](0366-hybrid-retrieval-bm25-dense-sparse-splade-colbert-late-interaction.html),
[GraphRAG and LazyGraphRAG](0371-graphrag-and-lazygraphrag-community-summaries-local-vs-global-search.html),
[MAG and TAG: memory- and tool-augmented generation](0375-mag-and-tag-memory-augmented-and-tool-sql-api-augmented-generation.html),
[Agentic RAG loops](0376-agentic-rag-plan-search-observe-loops-with-tools-and-sources.html),
[Self-RAG, CRAG, FLARE and adaptive RAG routing](0377-self-rag-crag-flare-and-adaptive-rag-routing.html),
[Citation, grounding and answer verification](0379-citation-grounding-and-answer-verification-design.html),
[Case: RAG platform v2](0419-case-design-a-rag-platform-v2-hybrid-agentic-citations.html),
[Hybrid vector+graph retrieval](0494-hybrid-vector-graph-retrieval-architecture-vector-seeding-bounded-traversal-reranking-and.html),
[Reranker thresholding as versioned config](0534-reranker-thresholding-as-versioned-config-score-monitoring-empty-rate-alerting-fail-open-vs-fail-closed.html)
and the composed latency/cost view in
[Design the end-to-end AI latency and cost budget](0538-design-the-end-to-end-ai-latency-and-cost-budget-composing-retrieval-caching-routing-and-serving-levers.html).
The genuine gap this page fills: none of those teaches *composing* the
patterns under a hard per-query dollar cap with knapsack-style
utility-per-token selection.

> Provenance and honesty note: prompted by a LinkedIn listicle of "10 RAG
> architecture patterns" (Palanisamy Ramasamy, seed link in Primary sources;
> framing only, nothing copied, author claims unverified). That list is a
> circulating template — the same 10 in the same order were posted months
> earlier by others — and it carries vendor promotion. Only three of its
> labels are canonical named methods from a defining paper (Self-RAG,
> Adaptive-RAG, CRAG), plus RAG itself (Lewis et al.) and GraphRAG
> (Microsoft) behind generic labels; agentic, memory, attention-based,
> cost-constrained and explainable are families or design goals, not single
> methods. The list also mixes axes, so the patterns are **not mutually
> exclusive** — a real system is usually standard + hybrid search + reranker
> + corrective gate + adaptive routing + citations simultaneously. All
> prices below are hypothetical and labelled.

## Intuition

Listicles ask "which RAG type should I pick?" That is the wrong question,
twice over. First, the patterns compose: adaptive routing decides *how much*
retrieval a query gets, hybrid search decides *what* is retrieved, a
corrective gate decides *whether the evidence is good enough to use*, and
citation verification decides *whether the answer is supported* — four
different jobs in one pipeline, not four competing architectures. Second,
every component spends from the same two budgets — dollars and milliseconds
— and the components interact: a corrective gate that triggers a second
retrieval round doubles retrieval spend; an agentic loop multiplies
*everything* downstream; a bigger context window bought to avoid reranking
is paid on every query forever. So the design question is: given a failure
mode, a risk class and a hard cap, which composition buys the most verified
quality per token — and what do you refuse to add?

## The composed architecture

```text
Query -> adaptive router (complexity + risk + budget class)
           |  no-retrieval | single-step | multi-step (escalation only)
           v
        hybrid retrieval (BM25 + dense, RRF) -> rerank (depth = f(cap))
           v
        corrective gate: grade evidence
           |  good -> compose context (knapsack under token cap)
           |  weak -> one priced retry: rewrite / widen / graph hop
           |  bad  -> abstain / escalate / human queue (never fabricate)
           v
        generate (model tier = f(cap, risk)) with claim-level citations
           v
        citation verification (entailment check) -> answer + retrieval trace
           |
        meter: actual $ vs cap, per component, per query class
```

Five rules make this a budgeted architecture rather than a pile of patterns:

1. **The router prices the query before spending.** Adaptive-RAG's
   contribution (Jeong et al. 2024) is routing by query complexity — no
   retrieval / single-step / multi-step — matching always-multi-step quality
   at roughly 44% of its time on their benchmark, with the honest caveat
   that their classifier was only ~55% accurate and oracle routing would do
   far better: the router *is* the headroom. In a capped system the router
   also assigns a budget class (e.g. FAQ $0.002, standard $0.01, regulated
   $0.05 — hypothetical), and every downstream component draws against it.
2. **Retrieval depth is a dial, not a constant.** Hybrid search (BM25 +
   dense fused by reciprocal rank fusion, RRF(d) = sum over rankers of
   1/(k + rank), k = 60) plus a cross-encoder reranker is the default
   evidence engine; candidate count, rerank depth and context size shrink
   or grow with the budget class. Fix chunking and hybrid search before
   buying exotic patterns — most "we need GraphRAG/agentic" failures are
   recall failures in disguise.
3. **The corrective gate spends only on evidence failure.** CRAG (Yan et
   al. 2024) grades retrieved documents and branches: correct → refine and
   generate; incorrect → discard, rewrite, search again (or fall back);
   ambiguous → blend. Under a cap, the retry is *priced in advance*: at most
   one corrective round inside the cap, chosen from a menu (query rewrite,
   widened candidate pool, one bounded graph hop, web fallback where policy
   allows), and if the cap cannot fund the retry the system abstains or
   escalates — it does not generate from evidence it just graded as bad.
4. **Context assembly is a knapsack, not top-k stuffing.** See maths below.
5. **Verification is bought by risk class, not uniformly.** Claim-level
   citation checking (ALCE-style entailment scoring, Gao et al. 2023) is
   mandatory for regulated/high-risk answers, sampled for standard traffic,
   skipped for low-stakes FAQ — because a citation is only as good as its
   entailment check: ALCE found roughly half of ChatGPT's ELI5 statements
   fully supported by their citations, and post-hoc citation attachment
   collapsed citation recall. "Explainable" is therefore a measured
   citation precision/recall property plus a retrieval trace (what was
   retrieved, what was excluded and why), not a pattern you switch on.

## Maths: the cap as an optimisation constraint

Per-query cost decomposes by component:

$$C(q) = C_{\text{route}} + C_{\text{retrieve}} + C_{\text{rerank}} + \frac{T_{\text{in}} \cdot p_{\text{in}} + T_{\text{out}} \cdot p_{\text{out}}}{10^6} + C_{\text{verify}} + C_{\text{retry}} \le C_{\text{cap}}(\text{class})$$

Context assembly then chooses chunks to maximise expected utility subject
to the token budget the cap leaves for input:

$$\max_{x_i \in \{0,1\}} \sum_i x_i u_i \quad \text{s.t.} \quad \sum_i x_i t_i \le T_{\text{budget}}, \qquad \text{greedy key: } \frac{u_i}{t_i} \text{ (utility per token)}$$

where $u_i$ is a calibrated utility (reranker score mapped through a
validation-fitted curve, discounted for near-duplicates and stale sources)
and $t_i$ is chunk tokens. Exact knapsack is unnecessary; greedy by
utility-per-token with a diversity penalty (MMR-style, see the diversity
page cross-linked from 0528) is within a few percent in practice and runs
in microseconds. The same utility-per-dollar logic selects *patterns*: a
component is added to a query class only if its measured quality delta per
dollar beats the next-best use of that dollar (more rerank depth, a bigger
model, a corrective round).

Two consequences candidates miss. First, **the cap binds at the tail, not
the mean**: a composition averaging $0.006 against a $0.01 cap still
breaches if corrective retries and agentic escalation concentrate in the
hardest 5% of queries — budget by query class and enforce per query, with
the retry/escalation rate as a monitored SLO. Second, **cost per successful
task, not cost per query**: an abstention that routes to a human costs more
than any retrieval round, so a cap set so tight that abstentions spike can
raise total cost while every per-query dashboard looks green.

## Worked example (all numbers hypothetical)

A support copilot, 1M queries/month, hard cap $0.01/query standard class.
Hypothetical prices: small model $0.50/$1.50 per M input/output tokens,
frontier $3/$15. Naive composition — frontier model, 12 chunks × 400
tokens, no router, no gate — costs about (5,200 × 3 + 400 × 15)/10^6 ≈
$0.0216/query: 2.2× over cap before any retry. Budgeted composition:
router sends 60% FAQ-class to small model + 4 chunks (≈ $0.0016), 35%
standard to small model + hybrid + rerank-20→6 chunks + sampled citation
check (≈ $0.0031), 5% hard/regulated to frontier + corrective gate with one
priced retry + full citation verification (≈ $0.019, funded from the
regulated class cap of $0.05, not the standard cap). Blended ≈ $0.003,
inside cap with headroom for the retry tail — and the quality spend went
where failure was measured (evidence grading on hard queries), not on
uniform frontier generation for password-reset questions. The refusal list
is part of the design: no agentic loop (single-hop support questions; it
would multiply cost for no measured gain), no GraphRAG (no relationship
questions in the failure log; indexing cost unjustified), no memory
(stateless tickets; privacy surface without a use case).

## Escalation and when-NOT triggers

| Add | Only when (measured) | Refuse when |
|---|---|---|
| Adaptive routing | Mixed query difficulty at volume | Uniform workload — router error for nothing |
| Hybrid search + rerank | Exact terms/IDs + semantics both matter; recall failures logged | Tiny clean corpus where dense alone saturates recall |
| Corrective gate (CRAG) | Noisy/inconsistent sources; bad-evidence answers observed | Curated corpus, high retrieval precision — false rejects tax every query |
| Self-RAG-style critique | Unsupported-claim rate high *after* gate + citations | As a prompt trick — real Self-RAG is trained reflection tokens (Asai et al. 2023); most production "Self-RAG" is an external grader, so name it that |
| Agentic loop | Multi-hop/multi-source/tool workflows with evals + permission model | Single-hop Q&A; latency/cost cap tight; no eval harness |
| GraphRAG / KG hybrid | Relationship/global-sensemaking questions dominate failures | Lookup QA — indexing is an LLM pass over every chunk, a cost/quality trade, not a free upgrade |
| Memory | Multi-turn personalisation with consent/retention design | Stateless tasks; stale memory pollutes retrieval; cross-user leakage risk |
| Full citation verification | Regulated/auditable answers; citation precision measured | Low-stakes internal search where sampled checks suffice |

Escalation is one-way priced: standard → corrective retry → agentic
multi-step → human, each step requiring budget headroom and a logged
trigger. De-escalation matters equally: if a query class's gate-pass rate
hits 99% for a month, the gate is taxing traffic it no longer protects —
sample it instead and bank the saving.

## Failure modes

- **Cap enforced on average, breached at the tail** — retry storms and
  agentic loops concentrate spend exactly where queries are hardest.
- **Router misclassification silently degrades hard queries** — monitor
  quality by routed class; a cheap route with rising abstentions is a false
  economy.
- **Gate false-rejects** — evaluator thresholds tuned on one corpus reject
  good evidence on another; version thresholds as config (see 0534) and
  alert on empty/grade distribution shift.
- **Utility miscalibration** — knapsack greedy on raw reranker scores
  stuffs near-duplicates; calibrate utility, penalise redundancy, cap per
  source.
- **Citation theatre** — citations attached post-hoc or unchecked; measure
  citation precision/recall (ALCE-style), reject uncited claims in
  regulated classes.
- **Degrade path untested** — the cap-hit behaviour (smaller model, fewer
  chunks, abstain) is code that runs only under pressure; load-test it.
- **Web fallback imports untrusted content** — CRAG's incorrect-branch web
  search needs source policy, or the gate trades stale evidence for
  poisoned evidence.

## Deployment — AWS / GCP / Azure

Equivalents by component, not clones; verify tier/region/GA before quoting.

| Component | AWS | GCP | Azure |
|---|---|---|---|
| Router / orchestration | Bedrock model routing, Step Functions / Lambda, AgentCore | Gemini platform model routing, Cloud Run / Workflows | Microsoft Foundry model router, Azure Functions / Logic Apps |
| Hybrid retrieval + rerank | OpenSearch (BM25+vector) + Bedrock Knowledge Bases rerank | Vertex AI Search / AlloyDB pgvector + ranking API | Azure AI Search hybrid + semantic ranker |
| Graph hop (if justified) | Neptune / Neptune Analytics | Spanner Graph / BigQuery graph queries | Cosmos DB Gremlin / Fabric graph |
| Generation tiers | Bedrock small/frontier models, prompt caching | Gemini Flash/Pro tiers, context caching | Foundry small/frontier models, prompt caching |
| Gate + verification | Bedrock Guardrails, custom evaluator on Lambda/SageMaker | Model Armor, custom evaluator on Cloud Run | Azure AI Content Safety, custom evaluator |
| Metering vs cap | CloudWatch + cost allocation tags, per-query component logging | Cloud Monitoring + BigQuery billing export | Application Insights + Cost Management |
| Abstain / human queue | Connect / SQS + review UI | Contact Center AI / Pub/Sub + review UI | Dynamics / Service Bus + review UI |

The cap itself is enforced in your orchestration layer on every cloud —
no managed RAG service sells a hard per-query dollar cap across routing,
retrieval, retries and verification; that composition logic is the system
you are designing.

## Interview follow-ups

- Cap halved overnight — what degrades first, in what order, and what do
  you refuse to degrade? Pointer: priced degrade ladder; verification on
  regulated class is last, rerank depth and context size first.
- Gate says evidence is bad but the cap cannot fund a retry — answer,
  abstain or escalate? Pointer: risk class decides; never generate from
  graded-bad evidence in regulated class; log the abstention as a cost.
- How do you prove the composition beats standard RAG? Pointer: labelled
  query set by class, quality + cost-per-successful-task Pareto, ablation
  per component — each pattern must pay rent.
- Router accuracy is only ~55% in the Adaptive-RAG paper — does that kill
  the design? Pointer: no — misroutes are priced (cheap route fails gate →
  corrective retry), and oracle headroom says invest in the router.
- When does GraphRAG earn its indexing cost here? Pointer: relationship/
  global questions in the failure log, amortised over query volume.

## Cheat sheet

Patterns compose; caps allocate. Router prices the query, hybrid+rerank
finds evidence, corrective gate grades it, knapsack assembles context by
utility per token, citations are verified by risk class, agentic/GraphRAG/
memory are escalation-only with measured triggers, and the refusal list is
written down. Enforce the cap per query at the tail, judge by cost per
successful task, and make every component pay rent in ablation.

## Primary sources

- Lewis et al. 2020, RAG — https://arxiv.org/abs/2005.11401
- Asai et al. 2023, Self-RAG — https://arxiv.org/abs/2310.11511
- Jeong et al. 2024, Adaptive-RAG — https://arxiv.org/abs/2403.14403
- Yan et al. 2024, CRAG — https://arxiv.org/abs/2401.15884
- Edge et al. 2024, GraphRAG — https://arxiv.org/abs/2404.16130
- Gao et al. 2023, ALCE citation evaluation — https://arxiv.org/abs/2305.14627
- Singh et al. 2025, Agentic RAG survey — https://arxiv.org/abs/2501.09136
- Seed (framing only, vendor promo, recycled template): Palanisamy
  Ramasamy, https://lnkd.in/p/dBVAHG2g

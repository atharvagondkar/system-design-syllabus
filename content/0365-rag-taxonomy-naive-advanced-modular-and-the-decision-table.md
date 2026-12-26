---
title: RAG taxonomy: naive, advanced, modular — and the decision table
group: 17 · Latest AI systems design
order: 365
---
# RAG taxonomy: naive, advanced, modular — and the decision table

> 17.4 The RAG family: types & when each wins · Priority P0

## Definition

**Retrieval-augmented generation (RAG)** grounds a model's answer in retrieved external content instead of relying only on parametric knowledge. The taxonomy: **naive RAG** is the basic pipeline — chunk documents, embed, retrieve top-k by similarity, stuff into prompt, generate. **Advanced RAG** adds improvements around that core: better indexing (metadata, hybrid search), pre-retrieval query processing (rewriting, routing), and post-retrieval refinement (reranking, compression). **Modular RAG** treats the pipeline as composable modules — routers, retrievers, rerankers, generators, verifiers — that can be rearranged, repeated, or replaced per query type, including agentic loops. The taxonomy matters because each step up buys quality with latency, cost, and complexity that must be justified per use case.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| query              |     | retrieve (naive/ad |     | generate with      |
|                    | --> | vanced/modular)    | --> | context            |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- evaluate + route ----+
```

## Intuition

Naive RAG fails in predictable ways: the query's wording does not match the document's, the right chunk ranks below plausible wrong ones, context is flooded with near-duplicates, and multi-hop questions need evidence no single retrieval returns. Advanced RAG patches each failure with a targeted stage. Modular RAG admits different questions need different pipelines — a definition lookup, a comparison, and a synthesis over 50 documents should not run identical machinery. The mature stance: start naive, measure where it fails on real queries, add exactly the module that fixes the measured failure.

## How it works

**Naive pipeline:** ingest → chunk (e.g. 512 tokens, overlap) → embed → vector index; query → embed → top-k (k≈5) → prompt with chunks → generate. Two model calls' worth of latency is really one generation plus embedding/retrieval milliseconds.

**Advanced additions, by stage.** Pre-retrieval: query rewriting/expansion, HyDE, routing to indexes, metadata filters (date, tenant, ACL). Indexing: hybrid BM25+dense, smaller chunks with parent expansion, contextual chunk prefixes, metadata enrichment. Post-retrieval: cross-encoder reranking of top-50 to top-5, deduplication, context compression, citation mapping.

**Modular:** modules with defined interfaces composed per query class; routing decides the path; loops repeat retrieval with refined queries; verification checks grounding before answering. Agentic RAG is the modular extreme where the model itself plans retrieval steps.

```
naive:    query -> embed -> top-k -> generate
advanced: query -> rewrite/route -> hybrid retrieve top-50 -> rerank top-5 -> compress -> generate
modular:  router -> [pipeline per query class] -> verify grounding -> answer or re-retrieve
cost/query grows with stages; measure quality gain per stage on an eval set
```

**Decision variables:** corpus size and churn, query hop count (single-fact vs multi-hop vs synthesis), freshness requirement, latency budget, ACL complexity, and answer verifiability needs. Evaluation separates retrieval quality (recall@k, MRR against labelled relevant chunks) from generation quality (faithfulness to retrieved context, answer correctness) — conflating them hides which stage to fix.

## Worked example

Hypothetical: an internal policy assistant over 40,000 documents. Naive RAG: recall@5 of 71% on a 300-question eval set; answers faithful but often missing the governing policy clause. Diagnosis: exact terms (policy codes, product names) are being missed by dense-only search, and top-k contains near-duplicate chunks from the same document. Advanced step: hybrid BM25+dense retrieval plus reranking lifts recall@5 to 88% and answer correctness from 64% to 81%, at a hypothetical added 120ms latency and modest reranker cost per query. A modular router then sends the 10% of questions that are comparisons ("how do policies A and B differ") through a decompose-and-retrieve-twice path, lifting that slice further. Each stage was added against a measured failure, not fashion.

## Comparisons & trade-offs

| Dimension | Naive | Advanced | Modular |
|---|---|---|---|
| Pipeline | Fixed, minimal | Fixed with added stages | Composed/routed per query |
| Latency | Lowest | +rerank/rewrite stages | Variable, loops possible |
| Cost per query | Embedding + 1 generation | +reranker, extra calls | Highest, query-dependent |
| Failure handling | None | Targeted patches | Routing, verification, retry |
| Best fit | Small stable corpus, simple QA | Production QA at scale | Mixed query types, multi-hop |
| Main risk | Silent retrieval misses | Stage complexity creep | Routing errors, unpredictability |

## Failure modes & traps

- **Skipping evaluation:** adding stages by intuition; each module must earn its latency on an eval set.
- **Retrieval/generation conflation:** blaming the model for chunks never retrieved; measure recall@k separately.
- **Chunking as afterthought:** chunk size and structure cap retrieval quality before any advanced stage runs.
- **Top-k flooding:** more chunks is not more grounding; duplicates and marginal chunks dilute attention.
- **Ignoring ACLs/freshness in taxonomy:** a pipeline that retrieves forbidden or stale content is wrong however accurate.
- **Modular maximalism:** routing and loops for a corpus that naive RAG already serves at 95%.

## Interview follow-ups

**Q: Naive, advanced, or modular — how do you choose?** A: Start naive, eval on real queries, add the stage that fixes the measured failure; modular routing only when query classes genuinely need different pipelines.

**Q: Where does advanced RAG add stages?** A: Pre-retrieval (rewrite, route, filter), indexing (hybrid, contextual chunks), post-retrieval (rerank, compress, dedupe).

**Q: How do you evaluate RAG stages separately?** A: Retrieval recall@k/MRR on labelled relevance; generation faithfulness and correctness given retrieved context.

**Q: When is RAG the wrong tool entirely?** A: Tiny stable knowledge that fits in context (use CAG/prompt), exact computation over structured data (use SQL/tools), or tasks needing reasoning over the whole corpus at once.

**Q: What does modular buy over advanced?** A: Per-query-class pipelines, retrieval loops, and verification — at routing complexity and variable cost.

## Cheat sheet

- Naive: chunk → embed → top-k → generate. Advanced: patch each stage. Modular: compose per query.
- Add stages against measured failures, not fashion.
- Measure retrieval (recall@k) separately from generation (faithfulness).
- Decision variables: corpus, churn, hop count, freshness, latency, ACLs.
- Hybrid retrieval + reranking is the highest-yield advanced step for most corpora.
- RAG alternatives: long context/CAG, SQL/tools, fine-tuning for behaviour.

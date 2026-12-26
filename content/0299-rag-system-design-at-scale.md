---
title: RAG system design at scale
group: 15 · AI/ML system design
order: 299
---
# RAG system design at scale

> 15.2 RAG, agents & ML platforms · Priority P0

## Definition

Retrieval-augmented generation grounds LLM answers in retrieved documents: an ingestion pipeline chunks and embeds a corpus into a vector/hybrid index; at query time, relevant chunks are retrieved, reranked, assembled into context, and the model generates an answer with citations. At scale, the system is two production pipelines — indexing with freshness/deletion propagation, and serving with latency/cost budgets — plus evaluation of retrieval quality and answer faithfulness as separate concerns.

## Intuition

The model is a reasoning engine with stale, generic knowledge; retrieval supplies current, specific, permissioned facts. Quality is usually retrieval-bound: if the right chunk is not in context, no prompt engineering saves the answer. Design therefore starts from corpus and query analysis — what documents, what questions, what freshness — not from model choice.

## Diagram

```
[Docs] --> [Chunk + embed] --> [Vector + BM25 index]
[Query] --> [Hybrid retrieve] --> [Rerank] --> [LLM + citations]
```

## How it works / Formal theory

Ingestion: source connectors → parsing (PDF/HTML/tables) → chunking (structure-aware, ~256–1,024 tokens, overlap) → embedding → index (vector ANN + BM25 for hybrid) with metadata (tenant, ACLs, timestamps, source version). Serving: query understanding (rewrite, decompose, HyDE variants) → hybrid retrieval (dense + sparse, reciprocal rank fusion) → reranking (cross-encoder over top 50–200) → context assembly (dedupe, order, token budget) → generation with citation instructions → post-checks (groundedness). Key quantities:

```
recall@k of retriever bounds answer quality; reranker lifts precision@top
context budget: system + chunks (e.g. 8 x 512) + history + output <= window
index size = chunks x dims x bytes (100M chunks x 1024 x 2B FP16 = 205 GB)
freshness lag = source change -> indexed; deletion propagation likewise
latency budget: embed 20ms + ANN 30ms + rerank 80ms + TTFT ... p95 target
```

Access control is enforced at retrieval: filter by tenant/ACL metadata before ranking (pre-filter) or the model will happily cite documents the user cannot see — post-filtering leaks through counts and citations. Freshness: incremental indexing via CDC/webhooks, tombstones for deletions, versioned chunks so answers cite current text. Evaluation: retrieval metrics (recall@k, MRR on labelled sets), answer metrics (faithfulness, citation accuracy, refusal correctness), online feedback; every index/model/prompt change regression-tested.

## Worked example

Hypothetical: enterprise support RAG over 2M documents (help centre, tickets, manuals), 50k queries/day, answers must respect per-customer entitlements. Chunking at ~512 tokens yields ~30M chunks; embeddings 1024-dim FP16 ≈ 61 GB vector data, sharded ANN index with replicas. Query path: hybrid retrieval top 100 (dense + BM25 fused), cross-encoder rerank to top 8, context ~4k tokens, generation with citations. Hypothetical latency: retrieval+rerank p95 250 ms, TTFT 700 ms. Quality programme: 500 labelled question→chunk pairs for recall@10 (target >90%), weekly faithfulness sampling by judge model plus human review of flagged answers. Freshness: help-centre edits indexed within 5 minutes via webhook; deleted documents tombstoned and purged from index within 1 hour, verified by probe queries. Failure drill: embedding model upgrade requires re-embedding 30M chunks — dual-index migration, not in-place mutation.

## Comparisons & trade-offs

| Choice | Pros | Cons | Notes |
| --- | --- | --- | --- |
| Dense vector only | Semantic match | Misses exact terms/IDs | Hybrid usually wins |
| Hybrid + rerank | Best quality | Latency, cost | Default at scale |
| Larger chunks | More context per hit | Dilution, fewer hits in budget | Structure-aware splitting |
| Fine-tuning instead | Behaviour/style | Stale facts, no citations | Complement, not substitute |
| Long-context stuffing | No retrieval misses | Cost, latency, lost-in-middle | Small corpora only |
| GraphRAG | Relationship questions | Indexing cost/complexity | Entity-heavy corpora |

## Failure modes & traps

- **ACL leakage** through retrieval without permission filtering — the catastrophic enterprise failure.
- **Chunking destroying meaning**: tables split from headers, code from comments; structure-aware parsing and metadata enrichment.
- **Stale/deleted content** still answering after source removal; deletion propagation with verification.
- **Retrieval quality unmeasured** while prompt tweaks chase symptoms; recall@k first.
- **Citation hallucination**: model cites chunks that do not support claims; groundedness checks and citation-constrained generation.
- **Context stuffing** with low-relevance chunks degrading answers (lost-in-the-middle); rerank and budget strictly.
- **Embedding/index version skew** during migrations mixing vector spaces.

## Interview follow-ups

**Q: Answers are wrong — debug order?** A: Check retrieved chunks for failing queries (recall), then rerank order, then context assembly, then generation faithfulness. Most fixes are retrieval-side.
**Q: Freshness SLA 1 minute for news corpus?** A: Streaming ingestion, incremental index updates, segment-based index with fast commit; accept slightly lower recall during merges.
**Q: Multi-tenant isolation design?** A: Tenant metadata pre-filter on every query, per-tenant quotas, optionally separate indexes for regulated tenants; probe tests for leakage.
**Q: Chunk size choice?** A: Match query granularity and document structure; evaluate recall@k across sizes; parent-child retrieval (small chunks to match, larger context to read) as refinement.
**Q: Cost reduction levers?** A: Smaller embedding dims/quantised vectors, caching frequent queries, rerank fewer candidates, route simple queries to small models.

## Operational notes

Operational maturity shows in corpus lifecycle management: owners per source, scheduled re-validation of connectors, duplicate and near-duplicate document handling, and quality sampling of newly indexed content before it answers users. Query analytics — zero-result queries, low-confidence retrievals, thumbs-down clusters — form the backlog for corpus and chunking improvements. A RAG system without that feedback loop decays as documents and questions drift apart, even if every component stays technically healthy.

## Cheat sheet

- Retrieval quality bounds answer quality: measure recall@k, rerank for precision.
- Hybrid dense+BM25, structure-aware chunks, metadata for ACL/freshness.
- Permission pre-filtering at retrieval; deletion propagation verified.
- Context budget explicit; citations checked for groundedness.
- Incremental indexing, dual-index migrations for embedding changes.
- Eval retrieval and answers separately; regression-test every change.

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

## Deep dive — derivations, edge cases and decision rules

RAG quality decomposes multiplicatively, which is why single-number accuracy hides the fixable term. An answer is grounded only if the needed evidence is retrieved, survives reranking into the context budget, and is then used faithfully by the generator. If those stage probabilities are $R$, $K$, and $F$, end-to-end grounded-answer rate is bounded by their product, and improving the strongest stage yields little. Retrieval recall itself depends on chunking geometry: a fact spanning a chunk boundary is retrievable only if overlap or parent-child structure preserves it, while overly large chunks dilute embedding similarity because the vector averages many topics. The context budget imposes a second derivation: with budget $C$ tokens and chunk size $s$, at most $C/s$ chunks fit, so precision at that cutoff, not recall at large $k$, is what generation sees:

$$P(\mathrm{grounded}) \le R \cdot K \cdot F, \qquad \mathrm{chunks\ in\ context} \le \frac{C}{s}$$

Latency and cost scale with the same variables: reranking $n$ candidates with a cross-encoder costs roughly $n$ forward passes, generation cost grows with context tokens, and embedding the corpus is a one-time cost amortised over queries — until the embedding model changes and the entire corpus must be re-embedded, a migration whose cost is proportional to corpus size and whose dual-index period doubles index memory. Freshness adds a queueing term: ingestion throughput must exceed document change rate at peak, or lag grows unboundedly regardless of average capacity.

Second quantified example (hypothetical): a pharmaceutical regulatory-affairs assistant over 400,000 documents averaging 6,000 tokens, chunked at 400 tokens with overlap, yielding about 7.5M chunks. Embedding at 768 dimensions FP16 is about 11.5 GB of vectors. Queries run 30,000/day; hybrid retrieval returns 120 candidates, reranking to 10 chunks gives 4,000 context tokens. Labelled evaluation hypothetically finds recall@120 of 0.94, rerank survival to top-10 of 0.93, and faithful use of 0.96, bounding grounded answers near 0.84 — the retrieval stage is the largest leak. Sensitivity check: if chunk size doubles to 800 tokens, chunk count roughly halves and index shrinks, but only 5 chunks fit the same context budget and embedding dilution hypothetically drops recall@120 to 0.89, lowering the bound to about 0.79 despite cheaper infrastructure. If rerank candidates double to 240, recall headroom rises but rerank latency roughly doubles; at a p95 budget already tight, that trade fails unless a distilled reranker replaces the cross-encoder. If document change rate doubles during a regulatory submission crunch, ingestion lag, not query serving, becomes the freshness risk.

Edge cases beyond the usual list: near-duplicate documents with conflicting versions (draft versus approved policy) retrieve together, and the generator must prefer the authoritative one — metadata-aware ranking, not similarity, decides. Tables and figures carry meaning in layout that text extraction destroys, so numeric answers fail while prose answers shine. Queries in a different language than the corpus degrade dense retrieval unevenly across language pairs. Permission filters with high selectivity can leave too few candidates after filtering, requiring over-fetch multipliers tuned per tenant. Finally, feedback loops where generated answers are indexed back into the corpus let hallucinations become retrieved evidence, compounding error with a veneer of citation.

Decision rules: if grounded-answer rate is low, then measure stage probabilities separately and fix the smallest term first, because the product bound makes other work nearly invisible. If facts are short and queries specific, then use smaller chunks with parent expansion, because precision at the context cutoff dominates. If exact identifiers, codes, or names matter, then hybrid retrieval is mandatory, because dense embeddings blur precisely those tokens. If freshness SLA is minutes, then design streaming ingestion and tombstone propagation before tuning prompts, because stale evidence cannot be prompted away. If embedding model migration is planned, then budget dual-index memory and re-embedding time as a launch gate, because mixed vector spaces silently destroy recall.

### Sources

- [Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks](https://arxiv.org/abs/2005.11401)
- [BEIR: A Heterogeneous Benchmark for Zero-shot Evaluation of Information Retrieval Models](https://arxiv.org/abs/2104.08663)

## Cheat sheet

- Retrieval quality bounds answer quality: measure recall@k, rerank for precision.
- Hybrid dense+BM25, structure-aware chunks, metadata for ACL/freshness.
- Permission pre-filtering at retrieval; deletion propagation verified.
- Context budget explicit; citations checked for groundedness.
- Incremental indexing, dual-index migrations for embedding changes.
- Eval retrieval and answers separately; regression-test every change.

---
title: Hybrid retrieval: BM25 + dense + sparse (SPLADE) + ColBERT late interaction
group: 17 · Latest AI systems design
order: 366
---
# Hybrid retrieval: BM25 + dense + sparse (SPLADE) + ColBERT late interaction

> 17.4 The RAG family: types & when each wins · Priority P0

## Definition

**Hybrid retrieval** combines multiple retrieval signals so their strengths cover each other's blind spots. **BM25** is lexical ranking over exact terms with term-frequency saturation and document-length normalisation. **Dense retrieval** embeds queries and passages into vectors and ranks by cosine similarity, capturing paraphrase and semantics. **Sparse learned retrieval (SPLADE)** produces high-dimensional sparse vectors over vocabulary terms with learned weights and term expansion, keeping inverted-index efficiency. **ColBERT-style late interaction** embeds every token and scores by summing, for each query token, its maximum similarity to any document token — fine-grained matching at higher storage/compute cost. Fusion (typically reciprocal rank fusion) merges ranked lists without needing comparable scores.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| query              |     | BM25 + dense +     |     | fusion + rerank    |
|                    | --> | SPLADE             | --> |                    |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- ColBERT late interaction ----+
```

## Intuition

Exact terms and meaning are different signals. A query containing a policy code, error string, or product SKU needs lexical precision that dense embeddings blur; a query phrased differently from the document needs semantic matching that BM25 cannot see. Production retrieval failures are usually one or the other, so running both and fusing ranks is the highest-yield upgrade over either alone. SPLADE and ColBERT are attempts to get semantic quality with lexical structure (SPLADE) or token-level precision (ColBERT), each paying in index size or query compute.

## How it works

**BM25** scoring, with term frequency tf, document length |d|, average length avgdl, and inverse document frequency IDF:

```
score(q,d) = sum over terms t in q: IDF(t) x tf(t,d)(k1+1) / (tf(t,d) + k1(1 - b + b|d|/avgdl))
typical k1 = 1.2-2.0 (tf saturation), b = 0.75 (length normalisation)
```

**Dense:** bi-encoder embeds query and passage independently; ANN index (HNSW/IVF) returns nearest neighbours by cosine/dot product. Fast, semantic, weak on rare exact tokens and negation.

**SPLADE:** a transformer outputs weights over the full vocabulary for query and document; documents are indexed in an inverted index with learned term weights including expansion terms not present in the text. Retrieval is sparse dot product — interpretable, exact-match capable, semantically expanded.

**ColBERT late interaction:** document stored as one vector per token (compressed, e.g. 128-dim, often quantised); score = Σ over query tokens of max over doc tokens of similarity. Storage is the catch: a 200-token chunk at 128 dims × 1 byte quantised ≈ 25.6 KB versus ~1 KB for a single 1024-dim float vector — roughly 25×. PLAID-style pruning makes query-time feasible.

**Fusion:** reciprocal rank fusion, score = Σ 1/(60 + rank_i) across retrievers, robust because it uses ranks not raw scores. Weighted fusion or learned reranking can follow. Retrieve top-50–200 per method, fuse, then cross-encoder rerank to top-5–10 for the prompt.

## Worked example

Hypothetical: support search over 2M articles. Queries split: 40% contain exact error codes, 60% are natural-language descriptions. Dense-only recall@10: 62% on error-code queries, 89% on descriptive. BM25-only: 94% and 68% respectively. Hybrid with RRF: 93% and 90% — near the best of both, because fusion promotes documents either method ranks highly. Adding SPLADE in place of BM25 might lift descriptive recall a few points via expansion, at reindexing cost. ColBERT reranking of the fused top-100 could add precision on nuanced queries, but index storage for 2M chunks × ~25 KB ≈ 50 GB quantised versus ~2 GB for single vectors — a deliberate infrastructure decision, not a default. Hypothetical figures illustrating the trade shape.

## Comparisons & trade-offs

| Method | Signal | Strength | Weakness | Index cost |
|---|---|---|---|---|
| BM25 | Exact terms | Codes, names, rare terms; fast | No paraphrase understanding | Small inverted index |
| Dense bi-encoder | Semantic similarity | Paraphrase, concepts | Blurs exact tokens, negation | One vector per chunk |
| SPLADE | Learned sparse terms | Expansion + exact match, interpretable | Model-dependent, reindex on change | Inverted index, larger postings |
| ColBERT | Token-level late interaction | Fine-grained matching quality | Storage ~10–30×, query compute | Per-token vectors |
| RRF fusion | Rank combination | Robust, no score calibration | Ignores score magnitudes | Negligible |

## Failure modes & traps

- **Dense-only for exact-match domains:** error codes, SKUs, legal citations silently missed; check query logs for exact-term share.
- **Fusing raw scores:** BM25 and cosine scales are incomparable; use rank fusion or normalisation.
- **Retrieving too shallow per method:** fusion cannot promote what neither list returned; top-50–200 per method before fusing.
- **Ignoring index update cost:** learned sparse/dense models tie the index to a model version; re-embedding a large corpus is a project.
- **ColBERT storage surprise:** per-token vectors multiply index size; quantisation and pruning are mandatory at scale.
- **No eval split by query type:** aggregate recall hides the exact-term slice failing.

## Interview follow-ups

**Q: Why hybrid instead of just a better embedding model?** A: Exact-term and semantic matching are different signals; even strong dense models blur rare codes and names that BM25 nails.

**Q: How does RRF fusion work?** A: Score each document by Σ 1/(60+rank) across retrievers — rank-based, so no score calibration between BM25 and cosine.

**Q: SPLADE versus BM25?** A: SPLADE learns term weights and expansion, keeping inverted-index retrieval while adding semantic reach; cost is model-tied indexing.

**Q: When is ColBERT worth it?** A: When matching quality on nuanced queries justifies 10–30× index storage and heavier query compute, usually as reranking over fused candidates.

**Q: How deep do you retrieve before fusion/reranking?** A: Top-50–200 per method, fuse, cross-encoder rerank to the 5–10 chunks that enter the prompt.

## Deep dive — derivations, edge cases and decision rules

### Why rank fusion works, and what depth buys

Reciprocal rank fusion scores a document $d$ across retrievers $i$ as

$$
\mathrm{RRF}(d) = \sum_i \frac{1}{k + \mathrm{rank}_i(d)}, \qquad k \approx 60
$$

The constant $k$ is a damping knob: with $k=60$, rank 1 contributes $1/61 \approx 0.0164$ and rank 10 contributes $1/70 \approx 0.0143$, so being first rather than tenth in one list matters less than appearing respectably in both lists — exactly the consensus behaviour hybrid retrieval wants. Lower $k$ toward 10 sharpens top-rank dominance; raise it and fusion approaches counting appearances. Depth interacts multiplicatively with recall: if BM25 and dense each retrieve $N$ candidates with per-method recall $R_B(N)$ and $R_D(N)$, fused recall is bounded by the union, roughly $R_B + R_D - R_{B \cap D}$, and no fusion rule can exceed that union. Doubling $N$ from 50 to 100 typically buys a few recall points at near-linear reranking cost, which is why depth is set by the reranker's latency budget, not by retrieval itself. SPLADE changes the cost shape rather than the fusion maths: learned expansion inflates posting lists, so query latency scales with total activated terms, while ColBERT's late interaction moves cost into storage, $S = N_{\text{chunks}} \times \bar{t} \times d \times b$ bytes for average tokens $\bar{t}$, dimension $d$, and $b$ bytes per component.

### A second example: marketplace catalogue search

Hypothetical: a marketplace indexes 4 million product listings; queries mix exact model numbers, brand-plus-attribute phrases, and vague intent ("gift for a runner"). Dense-only recall@20 is 0.58 on model-number queries; BM25-only is 0.93 there but 0.61 on vague intent. Hybrid RRF over top-100 from each reaches 0.91 and 0.84 respectively, then a cross-encoder reranks to the displayed 20. Sensitivity: cutting per-method depth to 25 saves reranker time but drops fused union recall on vague queries to about 0.76, because the right listing often sits at dense rank 40–80; raising depth to 200 gains under one further point while doubling rerank latency, a poor trade at marketplace query volumes. Storage sensitivity is starker for ColBERT: 4 million listings averaging 120 tokens at 128 dimensions int8 need $4\times10^6 \times 120 \times 128 \approx 61$ GB before index overhead, versus about 4 GB for single 1024-dim int8 vectors — justifiable only if late interaction demonstrably lifts conversion on the vague slice.

### Edges in the seams between retrievers

Tokenisation mismatch quietly sabotages lexical arms: if indexing splits model numbers on hyphens but queries do not, exact match evaporates. Dense arms degrade on negation and numeric constraints ("under 500 grams", "not refurbished"), returning semantically near but constraint-violating items that fusion may promote. SPLADE expansion can drift into neighbouring brands, an error that looks like relevance until measured per slice. Learned retrievers couple index to model version, so an embedding upgrade forces re-embedding the corpus while BM25 keeps serving — plan dual-index migration. Fusion itself hides failure: aggregate recall can rise while one slice collapses, and RRF's rank-only view cannot express "BM25 is certain, dense is guessing" without weighted variants. Finally, deduplication matters more in hybrid systems, because the same listing surfacing from both arms is consensus, while five near-identical listings from one arm is flooding.

### Decision rules

- If exact-token queries exceed roughly 10% of traffic or carry disproportionate value, then keep a lexical arm; dense-only is a known loss there.
- If fused union recall at depth $N$ is within one point of depth $2N$ on evals, then keep $N$ and spend the latency elsewhere.
- If one retriever's top-1 precision dwarfs the other's on a slice, then use weighted RRF for that slice rather than equal weights.
- If ColBERT storage $S$ exceeds the memory budget by more than the measured quality gain justifies, then restrict late interaction to reranking fused candidates.
- If an embedding or SPLADE model upgrade is planned, then budget full reindexing and run old and new indexes in shadow before cutover.

### Sources

- [SPLADE: sparse lexical and expansion model for first stage ranking](https://arxiv.org/abs/2107.05720)
- [ColBERT: efficient and effective passage search via contextualized late interaction](https://arxiv.org/abs/2004.12832)

## Cheat sheet

- BM25: exact terms, k1≈1.2–2.0, b≈0.75. Dense: semantics, weak on codes.
- SPLADE: learned sparse expansion in an inverted index.
- ColBERT: Σ_q max_d token similarity; storage ~25× single-vector.
- Fuse with RRF: Σ 1/(60+rank); retrieve deep, rerank shallow.
- Evaluate recall split by query type, especially exact-term queries.
- Hybrid is usually the highest-yield retrieval upgrade.

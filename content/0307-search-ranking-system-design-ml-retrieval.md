---
title: Search ranking system design (ML + retrieval)
group: 15 · AI/ML system design
order: 307
---
# Search ranking system design (ML + retrieval)

## Definition
ML search ranking orders documents for a query by predicted relevance and utility, combining lexical retrieval (BM25 over an inverted index), semantic retrieval (embedding ANN), and learned ranking models consuming query-document features. Unlike recommendations, search is intent-driven: the user states a need, and the system must handle misspellings, ambiguity, freshness, and exact-match demands such as product codes or names. Evaluation centres on NDCG, MRR, and zero-result rate, plus online successful-session rate.

## Intuition
Lexical search is a precise librarian who finds exact words; embeddings are a colleague who understands synonyms and paraphrase. Each fails where the other succeeds: embeddings blur exact identifiers, BM25 misses "sofa" for "couch". Modern systems run both retrievers, fuse the lists, and let a cross-encoder or GBDT ranker — which sees query and document together — make the final call on a few hundred candidates.

## Diagram

```
[Query] --> [Retrieval: BM25+ANN ~1000] --> [GBDT] --> [Cross-enc. top 50]
                                                                          |
                                                                          v
                                                                    [Results]
```

## How it works / Formal theory
Query understanding runs first: tokenisation, spell correction, entity recognition, intent classification (navigational, informational, transactional), and rewriting/expansion. Retrieval pulls candidates from shards. BM25 scores term-frequency saturation and length normalisation:

```
BM25(d,q) = Σ IDF(t) · tf(t,d)(k1+1) / (tf(t,d) + k1(1-b+b·|d|/avgdl))
k1 ≈ 1.2-2.0, b ≈ 0.75
reciprocal rank fusion: RRF(d) = Σ 1/(60 + rank_i(d)) over retrievers i
NDCG@k = DCG@k / ideal DCG@k;  DCG = Σ (2^rel - 1)/log2(i+1)
```

Ranking is tiered because cost scales with candidates: a light model (linear/GBDT over BM25, freshness, quality, click features) cuts 1,000 to 100; a heavy cross-encoder re-scores the top 50-100 where query-document attention pays off. Learning-to-rank training uses human judgments, click logs with position-bias correction (click models such as DBN, or inverse propensity weighting), and pairwise/listwise losses (LambdaRank optimises NDCG directly). Features include exact-match flags, field matches (title vs body), recency, authority/quality scores, and personalisation where appropriate.

Index architecture: documents sharded by ID hash; each shard returns local top-k; a merger combines. Near-real-time indexing (Lucene segment merges) makes new documents searchable in seconds to minutes. Vector indexes (HNSW) sit beside the inverted index, often in the same engine, with filtered ANN for constraints like price or availability.

Query-side caching exploits the power law: a small head of queries drives most traffic, so caching result pages for head queries with short TTLs cuts shard load sharply, while tail queries go uncached. Spell correction itself is a ranking problem — edit distance, keyboard proximity, and query-log frequency jointly score candidates, and correction must be conservative for names and codes where the 'misspelling' is the intent. Facets and filters add a second workload: aggregations over the matched set, usually computed from doc-values on the same shards, can cost more than ranking itself at high cardinality. Multilingual corpora need language detection, per-language analysers (stemming, stopwords, segmentation for CJK), and cross-lingual embeddings if users search in one language for documents in another.

## Worked example
Hypothetical: an e-commerce catalogue of 20M products, 5,000 search QPS peak, p99 budget 250 ms. BM25 returns 500 candidates in 30 ms across shards; ANN returns 300 in 15 ms; RRF fusion and dedupe leave ~600. A GBDT ranker scores 600 in 10 ms; a cross-encoder re-scores the top 60 at 0.5 ms each batched on GPU, 30 ms. Total sits well within budget, leaving room for spell correction and facets. Offline NDCG@10 improves from 0.71 (BM25 only) to 0.78 (hybrid + cross-encoder) on judged queries; zero-result rate falls from 4.1% to 1.8% after semantic fallback for queries with no lexical hits.

## Comparisons & trade-offs
| Method | Strength | Weakness | Role |
|---|---|---|---|
| BM25 lexical | exact terms, explainable, cheap | vocabulary mismatch | primary retrieval |
| Embedding ANN | synonyms, paraphrase | exact IDs, numbers, negation | recall booster |
| Hybrid + RRF | robust across query types | two indexes to maintain | default modern choice |
| GBDT LTR | fast, strong tabular features | shallow text interaction | mid-tier ranking |
| Cross-encoder | deepest query-doc matching | GPU cost per candidate | top-50 re-rank |
| LLM re-ranker | reasoning, instruction following | latency, cost, variance | high-value queries |

## Failure modes & traps
Training on raw clicks teaches position bias: the top result wins regardless of relevance. Semantic retrieval returning "similar but wrong" items for exact queries (model numbers, SKUs) destroys trust; exact-match boosts and intent routing fix this. Freshness features can swamp relevance for evergreen queries. Index staleness makes deleted or out-of-stock items rank. Personalisation leaking into navigational queries hurts more than it helps. Evaluating only head queries hides tail failure, where most distinct queries live; sample evaluation by frequency bands.

## Interview follow-ups
**Q: Zero lexical results — now what?** A: Spell correction, term dropping, semantic retrieval, category suggestions, while logging the query for catalogue gaps.
**Q: Why RRF instead of score normalisation?** A: BM25 and cosine scores are incomparable scales; rank fusion is robust without calibration, at some loss of score information.
**Q: Labels without human judges?** A: Click logs with position-bias correction, dwell time, reformulation signals; validate against a small judged set.
**Q: Where does the cross-encoder earn its cost?** A: Only on final tens of candidates, where precision gain outweighs GPU latency; never over the full corpus.
**Q: Navigational vs informational?** A: Navigational wants one exact destination fast; informational wants coverage and diversity — route blending by intent.

## Cheat sheet
- BM25 k1≈1.2-2.0, b≈0.75; hybrid lexical+ANN fused by RRF, constant 60.
- Tiered ranking: retrieve ~1,000 → GBDT → cross-encoder top 50-100.
- NDCG@k, MRR, zero-result rate; correct click position bias before training.
- Exact-match protection for IDs/names; semantic fallback for zero results.
- Shard and merge top-k; near-real-time segment indexing for freshness.

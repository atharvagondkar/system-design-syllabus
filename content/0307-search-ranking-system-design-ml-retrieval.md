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

## Deep dive — derivations, edge cases and decision rules

### Shard fan-out turns small tail risks into certainties
Search latency is set by the slowest shard that must answer. If each of $S$ shards independently exceeds a latency threshold with probability $p$, the probability at least one shard is slow is:

$$P(\text{any slow})=1-(1-p)^S\approx Sp\quad\text{for small }p$$

With $p=0.01$ per shard and $S=64$, about $47\%$ of queries encounter a shard beyond its individual p99. Adding shards for capacity therefore worsens tail latency unless per-shard latency improves or hedged requests, replica choice, and early termination are used. Index size has its own arithmetic: posting lists store document IDs and term frequencies, often delta-encoded and compressed to a few bytes per posting. A corpus of $100$ million documents averaging $120$ indexed terms has $12$ billion postings; at $3$ bytes each, postings alone occupy $36$ GB before dictionaries, norms, doc-values, and replicas. Replication multiplies storage but also supplies query throughput and tail-latency choice. Filtered ANN adds another mechanism: if a filter admits only $0.1\%$ of vectors, naive post-filtering of $1{,}000$ neighbours yields about one admissible result, so pre-filtering or filter-aware graph traversal becomes necessary.

### Job search, varying selectivity of filters
Imagine a hypothetical jobs platform with $6$ million listings and $900$ searches/s at peak. Hybrid retrieval returns $800$ candidates, a GBDT cuts to $80$, and a cross-encoder reranks those $80$. Users frequently filter by city, remote status, salary band, and visa sponsorship. A broad query in a large city admits $8\%$ of listings, so post-filtering $800$ semantic neighbours leaves about $64$ candidates, workable. Sensitivity appears when sponsorship plus a rare skill admits $0.05\%$: post-filtering leaves an expected $0.4$ candidates, causing empty or irrelevant pages despite thousands of matching jobs existing. The remedy is to intersect filter bitmaps with retrieval, or run lexical retrieval constrained by filters and use semantic scoring only within that set. Latency also shifts: cross-encoding $80$ pairs at $0.4$ ms each in a batch costs about $32$ ms of GPU work, but if candidate count doubles to $160$ to compensate for filtering losses, reranking cost doubles while precision may still suffer. Filter selectivity, not model size, is the controlling variable.

### Relevance failures users notice immediately
Exact identifiers, error codes, and quoted phrases must not be paraphrased away by semantic retrieval. Negation is fragile: embeddings often place “no travel required” near “travel required”. Freshness boosts can bury authoritative evergreen pages beneath newly updated low-quality copies. Click-trained rankers learn that sensational titles attract clicks, then amplify them. Spell correction may “fix” a rare surname or product name into a common word, destroying navigational intent. Facet counts computed on a truncated candidate set mislead users about available inventory. Personalisation can leak across shared devices or make identical queries irreproducible during support investigations. Deleted documents lingering in one replica create inconsistent results that look like ranking randomness.

### Routing and tiering thresholds
If filter selectivity falls below $1\%$, then use filter-aware retrieval rather than post-filtering a fixed neighbour list. If a query contains a quoted phrase, SKU-like token, or error code, then require lexical exact match and let semantic results only supplement. If shard count exceeds $32$, then budget explicitly for tail latency with replica hedging or partial-result deadlines. If cross-encoder gain in NDCG@10 is under $0.005$ on judged queries, then restrict it to high-value or ambiguous queries. If zero-result rate exceeds $2\%$ for head queries, then trigger spell correction, term relaxation, and semantic fallback in that order. If freshness is not part of intent, then cap recency boost so it cannot outweigh a large relevance gap. If click data lacks position-bias correction, then do not train the final ranker on it without a judged validation set.

### Sources
- [Elasticsearch similarity module](https://www.elastic.co/guide/en/elasticsearch/reference/current/index-modules-similarity.html)
- [Apache Lucene](https://lucene.apache.org/core/)

## Cheat sheet
- BM25 k1≈1.2-2.0, b≈0.75; hybrid lexical+ANN fused by RRF, constant 60.
- Tiered ranking: retrieve ~1,000 → GBDT → cross-encoder top 50-100.
- NDCG@k, MRR, zero-result rate; correct click position bias before training.
- Exact-match protection for IDs/names; semantic fallback for zero results.
- Shard and merge top-k; near-real-time segment indexing for freshness.

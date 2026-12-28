---
title: Vector databases and ANN indexes (HNSW, IVF)
group: 5 · Databases
order: 104
---
# Vector databases and ANN indexes (HNSW, IVF)

> 5.3 Database types & specialised stores · Priority P0
## Definition

A vector database stores high-dimensional embedding vectors — dense numeric representations of text, images, or other data produced by ML models — and answers approximate nearest neighbour (ANN) queries: given a query vector, find the k stored vectors most similar under cosine similarity, dot product, or Euclidean distance. Exact search over millions of vectors is too slow or expensive, so ANN indexes (HNSW graphs, IVF partitions, product quantisation) trade a small recall loss for orders-of-magnitude speed. Vector search underpins semantic search, recommendation, deduplication, and retrieval-augmented generation (RAG).

## Intuition

Embeddings place items in a space where closeness means similarity of meaning: "king" near "queen", a photo of a beach near captions about beaches. Finding neighbours in 768 or 1,536 dimensions cannot use ordinary indexes — space is too vast and distances concentrate — so ANN structures organise the space for greedy navigation. HNSW builds a road network: highways connecting distant hubs for fast long jumps, local streets for fine search; you enter at a highway exit and greedily walk downhill toward the query. IVF divides the map into districts (Voronoi cells around centroids) and searches only the nearest few districts. Both can occasionally miss a true neighbour across a boundary — that is the recall you trade for speed.

## Diagram

```text
Text/image --> Embedding model --> vector (e.g. 768 dims)
Ingest: vectors --> ANN index (HNSW graph / IVF clusters)
Query vector --> nearest neighbours (approx) --> top-k + metadata filter
Exact scan too slow at scale; recall vs latency/memory is the trade.
```

## How it works

**Similarity and normalisation.** Cosine similarity measures angle, ignoring magnitude; for unit-normalised vectors it equals dot product, which is what most systems compute. Embedding model choice dominates quality: dimension (384–3,072), language/domain fit, and consistency — query and documents must use the same model/version, and changing models means re-embedding the corpus.

**HNSW (hierarchical navigable small world).** Multi-layer proximity graph: upper layers sparse with long links, bottom layer contains all vectors linked to M nearest neighbours (M ≈ 16–48). Search greedily descends layers, then beam-searches the bottom layer with candidate list size efSearch. Higher efSearch and M raise recall and cost. Memory: vectors plus graph links — 1M vectors x 768 dims x 4 bytes ≈ 3 GB raw, plus graph overhead; quantisation (scalar/product) compresses at some recall cost. HNSW excels at low-latency, high-recall queries and incremental inserts; deletes are typically tombstoned with periodic rebuilds.

**IVF (inverted file).** K-means clusters vectors into nlist cells; each vector stored in its nearest centroid's list. Query probes nprobe nearest cells and scans their vectors (often PQ-compressed). Recall rises with nprobe; latency rises linearly. IVF suits very large corpora and batch/GPU settings; it needs training data for centroids and rebalancing as data drifts. IVF-PQ compresses vectors to codes (e.g. 8–64 bytes/vector), enabling billions of vectors in RAM with lower recall.

```
recall@k = |ANN top-k ∩ exact top-k| / k     (target often 0.95-0.99)
HNSW knobs: M (links), efConstruction (build quality), efSearch (query effort)
IVF knobs:  nlist (cells), nprobe (cells searched), PQ code size
memory ≈ N x dims x bytes/dim  (+ graph/index overhead)
```

**Metadata filtering.** Real queries filter (tenant, date, category) plus similarity. Pre-filtering (restrict candidates then search) can starve ANN graphs of navigable paths; post-filtering (search then filter) can return fewer than k results. Production systems use filter-aware graph traversal, payload indexes, or partition-per-tenant designs. This interaction — not raw ANN speed — is where vector system design gets hard, especially multi-tenancy isolation.

**System shape.** Options: dedicated vector DB (Pinecone, Weaviate, Qdrant, Milvus), vector extension in existing stores (pgvector, Elasticsearch/OpenSearch kNN, Redis), or library (FAISS) embedded in a service. RAG pipeline: chunk documents, embed, index with metadata, retrieve top-k (often hybrid with BM25), rerank with a cross-encoder, stuff into LLM context with citations. Freshness: streaming upserts vs periodic rebuilds depending on churn.

## Worked example (hypothetical)

Hypothetical: a support-knowledge RAG system, 2 million chunks, 768-dim embeddings, query load 200/sec, p95 latency budget 150 ms for retrieval. Memory: 2M x 768 x 4B ≈ 6.1 GB vectors; HNSW graph overhead maybe +30–50%; fits one large node, but replicate/shard for availability — say 3 shards by tenant hash with replicas. HNSW with M=16, efSearch=100 typically yields recall@10 around 0.97+ on such corpora (validate on your data with exact-search ground truth on a sample). Hybrid retrieval: BM25 for exact error codes and product names, vector for paraphrased questions, reciprocal-rank fusion, then cross-encoder rerank of top 50 to top 8 for the LLM. Tenant filtering via payload index plus per-tenant routing for large tenants. Evaluation: golden question set measuring recall@k and answer groundedness, re-run on every embedding-model or chunking change — chunking strategy often matters more than index tuning.

## Comparisons & trade-offs

| Index | Recall/latency | Memory | Updates | Best fit |
|---|---|---|---|---|
| Exact (flat) | Perfect, slow at scale | Vectors only | Trivial | Small corpora, ground truth |
| HNSW | High recall, low latency | Vectors + graph | Incremental inserts | Online serving, RAG |
| IVF (+PQ) | Tunable, scans cells | Compressed possible | Retrain/rebalance care | Huge corpora, batch |
| DiskANN-style | High recall from SSD | Low RAM | Rebuild-oriented | Billion-scale, cost-sensitive |
| pgvector in Postgres | Good to ~millions | In-DB | Transactional with data | Simplicity, existing Postgres |

## Failure modes & traps

- **Embedding model mismatch:** documents and queries embedded by different models/versions — similarity becomes meaningless.
- **Recall unmeasured:** tuning efSearch/nprobe by latency alone; measure recall@k against exact search on samples.
- **Filter starvation:** post-filtering returning empty results for selective metadata filters.
- **Chunking neglect:** chunks too large dilute meaning, too small lose context; retrieval quality is capped before indexing begins.
- **Memory underestimation:** graph overhead and replicas multiply raw vector maths.
- **Stale index vs source:** deleted/updated documents still retrieved; sync deletions and version metadata.
- **Pure vector search for exact identifiers:** SKUs/error codes need lexical matching; hybrid retrieval covers both.

## Interview follow-ups

**Q: HNSW vs IVF?** A: HNSW is a navigable graph — low latency, high recall, memory-heavy, incremental. IVF partitions space into cells and scans probed cells — compressible, huge scale, needs training and nprobe tuning.

**Q: What is recall@k and how do you tune it?** A: Fraction of true top-k neighbours returned; raise efSearch (HNSW) or nprobe (IVF) to trade latency for recall, validated against exact search.

**Q: How does metadata filtering complicate ANN?** A: Pre-filtering can disconnect graph paths, post-filtering can return too few results; use filter-aware traversal, payload indexes, or tenant partitioning.

**Q: Cosine vs dot product vs Euclidean?** A: Cosine for direction/meaning with normalised vectors (equals dot product); Euclidean when magnitude matters; match the embedding model's training objective.

**Q: Dedicated vector DB or pgvector?** A: pgvector when corpus is modest and transactional co-location helps; dedicated/sharded systems when scale, latency, or filter complexity outgrow the relational node.

## Deep dive — derivations, edge cases and decision rules

### Mechanism: distance concentration and graph navigability

In high dimensions, pairwise distances concentrate: for random unit vectors in $d$ dimensions, cosine similarities cluster near 0 with standard deviation about $1/\sqrt{d}$, so at $d=768$ almost all pairs score within $\pm 0.07$ of zero and the nearest neighbour is only marginally closer than the median — exact indexes based on spatial partitioning (k-d trees) degenerate toward linear scan. HNSW sidesteps this by making search a greedy walk on a proximity graph: each node links to $M$ neighbours chosen with a diversity heuristic (prefer neighbours in different directions over the $M$ closest), which keeps the graph navigable so greedy descent reaches the query's region in roughly $O(\log N)$ hops. Layer assignment is exponential, $P(\text{level}\ge \ell)=e^{-\ell/m_L}$, giving sparse upper layers that act as express lanes. IVF instead quantises the space: with `nlist` cells, probing `nprobe` of them scans a fraction $\text{nprobe}/\text{nlist}$ of the corpus, so recall is governed by how often true neighbours fall outside probed cells — a boundary effect that worsens as cells shrink.

$$
\sigma_{\cos}\approx \frac{1}{\sqrt{d}},\qquad P(\text{level}\ge\ell)=e^{-\ell/m_L},\qquad \text{IVF scanned fraction}\approx\frac{\text{nprobe}}{\text{nlist}}
$$

### Second worked example (hypothetical): image deduplication sensitivity

Hypothetical: a photo platform deduplicates 300 million images embedded at 512 dimensions, checking each upload (2,000/sec) against the corpus for near-duplicates at cosine $\ge 0.97$. Raw vectors are $300\text{M}\times512\times4\text{B}=614$ GB — too much RAM for float32 HNSW once graph links ($M=16$, roughly 128+ bytes/vector) add $\approx 40$ GB. Scalar quantisation to int8 cuts vectors to 154 GB with typically small recall loss at this threshold, and product quantisation to 64 bytes/vector reaches 19 GB but risks blurring the sharp 0.97 boundary, where a $\pm0.01$ score error flips accept/reject decisions. Sensitivity to threshold matters more than index choice: at 0.97 the true duplicate rate might be 0.1% of uploads, but loosening to 0.92 could match 3% (same scene, different shot), overwhelming human review. The design therefore uses ANN only for candidate generation — retrieve top 20 by quantised index, then rescore those 20 against exact float vectors fetched from SSD/object storage — so quantisation error affects recall of candidates, not the final threshold decision. Raising `efSearch` from 64 to 256 roughly quadruples distance computations per query; at 2,000 queries/sec that is the difference between about 2 and 8 CPU cores devoted to traversal, worth paying only if measured recall@20 at 64 falls below target.

### Edge cases and failure analysis

Deleted vectors linger as tombstones in HNSW graphs; heavy churn (say 10% daily replacement) degrades navigability as paths route through dead nodes, until a rebuild restores recall — monitor recall on a probe set, not just latency. Distribution shift is subtler: if a new embedding model version embeds queries slightly differently, similarities compress and thresholds calibrated on the old model silently misfire. Filtered search with a selective predicate (one tenant = 0.01% of vectors) can return empty results under post-filtering even with `efSearch` in the hundreds, because the graph walk never enters the tenant's region. Adversarial or degenerate inputs — all-zero vectors, duplicated vectors — create hubs that dominate neighbour lists and distort traversal. Finally, recall measured on random queries overstates recall on hard queries near cluster boundaries, exactly where duplicates and RAG edge cases live.

### Decision rules and thresholds

Below roughly 100k–1M vectors, brute-force exact search (especially GPU/BLAS batched) is simpler and often fast enough; adopt ANN when exact scan latency or cost measurably breaks budget. Target recall@k of 0.95–0.99 for RAG, but near 0.999 candidate recall for dedup/compliance where a miss is a policy failure. Use $M=16$–$32$ and tune `efSearch` upward until recall plateaus on sampled exact ground truth; if doubling `efSearch` gains under 0.001 recall, stop. Choose IVF-PQ when corpus memory exceeds available RAM by $4\times$ or more; choose HNSW when p95 latency under ~50 ms and frequent inserts dominate. Always rescore with exact vectors when a hard similarity threshold decides an outcome.

### Sources

- [HNSW paper (Malkov & Yashunin)](https://arxiv.org/abs/1603.09320)
- [FAISS](https://github.com/facebookresearch/faiss)

## Cheat sheet

- ANN trades recall for speed; measure recall@k, tune efSearch/nprobe.
- HNSW = graph navigation; IVF = cell partitioning (+PQ compression).
- Same embedding model for docs/queries; re-embed on model change.
- Hybrid lexical+vector with reranking; filtering is the hard part.

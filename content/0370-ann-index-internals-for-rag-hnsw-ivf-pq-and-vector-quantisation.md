---
title: ANN index internals for RAG: HNSW, IVF, PQ and vector quantisation
group: 17 · Latest AI systems design
order: 370
---
# ANN index internals for RAG: HNSW, IVF, PQ and vector quantisation

> 17.4 The RAG family: types & when each wins · Priority P1

## Definition

**Approximate nearest neighbour (ANN) indexes** trade a little recall for large speed gains when searching vectors. **HNSW** (Hierarchical Navigable Small World) builds a multi-layer proximity graph; search greedily descends from sparse top layers to the dense base layer. **IVF** (Inverted File) partitions vectors into Voronoi cells via k-means; search probes only the nearest cells. **Product Quantisation (PQ)** compresses vectors by splitting them into sub-vectors, each replaced by a codebook index — 1 byte per sub-vector. **Scalar/binary quantisation** compresses each dimension to int8 or 1 bit. These combine: IVF-PQ is the classic large-scale recipe; HNSW with quantised vectors is the common RAG default.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| vectors            |     | HNSW / IVF-PQ      |     | ANN candidates     |
|                    | --> | index              | --> |                    |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- recall vs latency ----+
```

## Intuition

Exact search over N vectors of dimension d costs O(N·d) per query — at 10M vectors × 1024 dims, that is 10 billion operations, far beyond interactive latency. ANN structures exploit geometry: nearby points cluster, so a graph walk (HNSW) or cell pruning (IVF) visits a tiny fraction of vectors and still finds near-exact neighbours. Quantisation attacks the other cost — memory and bandwidth: smaller vectors mean more fit in RAM/cache and distance computations get cheaper, at some recall loss that reranking with full vectors can recover.

## How it works

**HNSW:** each vector is a node; layers are assigned randomly with exponentially decreasing probability; nodes link to M nearest neighbours per layer. Search starts at the top layer entry point, greedily moves to closer nodes, descends, and at the base layer runs a beam search with width efSearch. Key parameters: M (links per node, 16–64), efConstruction (build quality), efSearch (query recall/latency knob). Memory: vectors plus graph overhead — M=32 implies roughly 64 stored neighbour IDs per vector across layers, a real cost at scale. Updates: inserts are natural; deletes are tombstones with periodic rebuild.

**IVF:** train k-means centroids (nlist cells, often ~√N to 4√N); assign each vector to its nearest cell; query probes nprobe nearest cells and scans their members. Recall rises with nprobe; latency likewise. Skewed data creates overloaded cells. IVF suits very large, relatively static corpora and GPU batch search.

**PQ:** split a 1024-dim vector into 64 sub-vectors of 16 dims; learn 256 centroids per subspace; store 64 bytes instead of 4 KB (float32) — 64× compression. Distance approximated via precomputed lookup tables (asymmetric distance computation). **Scalar quantisation** to int8 gives 4× compression with small recall loss; **binary quantisation** 32×, usually with oversampling + rerank using full-precision vectors.

```
exact: O(N x d) per query          HNSW: ~O(log N) hops, efSearch beam
IVF: scan nprobe/nlist of corpus   PQ: 1024 dims -> 64 bytes (64x smaller)
recall@10 targets: 0.95+ typical; tune efSearch / nprobe / oversample to hit it
```

**RAG sizing example logic:** vectors dominate memory; graph/quantisation choices decide whether the index fits in RAM on one node or needs sharding.

## Worked example

Hypothetical: 5M chunks, 1024-dim embeddings. Float32 storage: 5M × 1024 × 4 B = 20.5 GB, plus HNSW graph at M=32 adding roughly 5M × 64 × 4 B ≈ 1.3 GB plus overhead — a large-memory node. Int8 scalar quantisation cuts vectors to ~5.1 GB with typically small recall loss, recoverable by reranking top-100 with float vectors stored on disk. Binary quantisation: ~0.64 GB, enabling in-memory search with 4–8× oversampling then exact rerank. IVF-PQ alternative: 64-byte codes → 320 MB total, probing 32 of 4096 cells scans ~0.8% of the corpus per query — but recall and update handling need care, and training centroids on representative data matters. The interview point: state recall target, latency budget, and memory math, then pick the structure — not the reverse.

## Comparisons & trade-offs

| Index | Recall/latency | Memory | Updates | Best for |
|---|---|---|---|---|
| HNSW | Excellent recall, low latency | High (vectors + graph) | Insert-friendly, delete tombstones | RAG default, up to tens of millions |
| IVF (flat) | Tunable via nprobe | Vectors only | Cell reassignment on drift | Large static corpora, GPU |
| IVF-PQ | Good with tuning | Very low (codes) | Retrain codebooks periodically | Billion-scale, memory-bound |
| HNSW + int8 SQ | Near-HNSW | ~4× smaller vectors | As HNSW | Memory-constrained RAG |
| Binary quantisation + rerank | Good with oversampling | ~32× smaller | As base index | Huge corpora, cheap first pass |
| Exact (flat) | Perfect recall | Full vectors | Trivial | Small corpora (<100k), ground truth |

## Failure modes & traps

- **Recall measured on the wrong distribution:** ANN recall collapses under filtered search (ACL/metadata) if filters apply after ANN; use filter-aware indexes or oversample.
- **HNSW memory surprise:** graph overhead plus vectors exceeds RAM; budget both, consider quantisation.
- **IVF cell skew:** clustered data overloads hot cells; monitor cell sizes, retrain centroids as data drifts.
- **Quantisation without rerank:** PQ/binary recall loss flows straight into answer quality; oversample and rerank with precise vectors.
- **Delete-heavy workloads on HNSW:** tombstones accumulate, recall degrades; plan rebuilds.
- **Tuning efSearch/nprobe by guess:** sweep parameters against recall@k and p95 latency on representative queries.

## Interview follow-ups

**Q: HNSW or IVF for a RAG corpus?** A: HNSW for up to tens of millions of vectors with updates and low latency; IVF-PQ when memory or billion-scale dominates and the corpus is relatively static.

**Q: How do you cut index memory 4–30×?** A: Scalar int8 (4×), PQ (up to ~64×), binary (32×) — each with oversampling and full-precision rerank to recover recall.

**Q: What do M and efSearch control in HNSW?** A: M is graph connectivity (memory/build vs recall); efSearch is query beam width (latency vs recall), tunable per query.

**Q: How do metadata filters interact with ANN?** A: Post-filtering destroys recall when filters are selective; use filter-aware traversal or retrieve with oversampling proportional to selectivity.

**Q: How do you validate an ANN configuration?** A: Recall@k against exact search on representative queries, plus p95 latency and memory, swept over efSearch/nprobe.

## Cheat sheet

- HNSW: layered proximity graph; M connectivity, efSearch recall/latency knob.
- IVF: k-means cells, probe nprobe; PQ: sub-vector codebooks, 64 B vs 4 KB example.
- Int8 ≈ 4×, binary ≈ 32× compression; oversample + rerank to recover recall.
- Memory math first: vectors + graph overhead decides node size/sharding.
- Filters after ANN kill recall — filter-aware search or oversample.
- Tune against recall@k vs exact ground truth and p95 latency.

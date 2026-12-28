---
title: Vector search serving: ANN index scaling and sharding
group: 15 · AI/ML system design
order: 300
---
# Vector search serving: ANN index scaling and sharding

> 15.2 RAG, agents & ML platforms · Priority P0

## Definition

Vector search serving answers nearest-neighbour queries over embedding vectors at scale using approximate nearest neighbour (ANN) indexes — HNSW graphs, IVF partitions, product quantisation — trading a small recall loss for orders-of-magnitude speed over exact scan. Serving design covers index memory footprint, sharding/replication layout, filtered search, update/delete handling, and the recall-latency-cost frontier that every RAG and recommendation system negotiates.

## Intuition

Exact nearest neighbours over 100M vectors means reading all of them per query — gigabytes of memory traffic for one answer. ANN indexes organise space so a query visits a tiny, promising fraction. The intuition is a library with a good catalogue versus reading every book: approximation is the price of interactivity, and recall@k is how you keep the price honest.

## Diagram

```
[Vectors] --> [ANN index shards: HNSW/IVF+PQ] --> [Top-K per shard]
                                                      |
                                                      v
                                              [Merge + rerank]
```

## How it works / Formal theory

**HNSW**: multi-layer navigable small-world graph; search greedily descends layers, exploring ef candidates. Memory-heavy (vectors + graph edges), excellent recall/latency, awkward updates/deletes. **IVF**: cluster vectors into nlist cells; query probes nprobe nearest cells; pairs with **PQ** compression (vectors encoded as codebook indices, 8–64x smaller) at recall cost. **DiskANN**-style graph on SSD for billion-scale beyond RAM. Sizing maths:

```
raw vectors: N x dims x bytes; 100M x 1024 x 2B (FP16) = 205 GB
HNSW overhead: ~ M x 2 links x 4B + overhead ~= 100-200 B/vector extra
PQ m=64 subquantisers: 64 B/vector -> 6.4 GB for 100M (plus rerank data)
recall@10 target typically 0.95-0.99; tune ef/nprobe on labelled queries
sharding: partition by tenant/hash/time; query fans out, merges top-k
```

Filtered search is the performance cliff: ANN index plus metadata filter (tenant, date, ACL) can destroy recall if filtering is post-hoc (top-k all filtered out) or slow if pre-filtering scans. Solutions: filter-aware graph traversal, per-tenant indexes/partitions for strong isolation, IVF cells aligned with filter dimensions, over-fetching with adaptive k. Updates: append to delta index, periodic rebuild/compaction; deletes via tombstones filtered at query, reclaimed on rebuild. Replication for QPS and availability; query routing by shard key when possible to avoid fan-out.

## Worked example

Hypothetical: RAG platform, 80M chunks, 1024-dim embeddings, 2,000 queries/s peak, p95 latency 50 ms, recall@10 ≥ 0.97. Raw FP16 vectors = 164 GB. HNSW with M=16: graph overhead ~80M × 150 B ≈ 12 GB; total ~176 GB plus metadata — shard across 8 nodes (22 GB each) with 2x replication = 16 nodes, query fans out to 8 shards merging top-50 each for reranking. Alternative PQ-compressed IVF: 80M × 64 B ≈ 5 GB total, one node could hold it, but recall@10 hypothetical 0.90 without rerank; adding exact rerank of top 200 candidates from stored FP16 vectors on SSD recovers 0.97 at added latency. Decision: HNSW sharded for latency-critical tier; PQ tier for cold/archive corpus. Filter design: tenant pre-partitioning for large tenants, filter-aware traversal for the long tail, with recall measured under realistic filter selectivity — not unfiltered benchmarks.

## Comparisons & trade-offs

| Index | Memory | Recall/latency | Updates | Fits |
| --- | --- | --- | --- | --- |
| HNSW | High | Excellent | Hard deletes | Latency-critical, RAM fits |
| IVF-PQ | Very low | Good with rerank | Easier rebuild | Huge corpora, cost-sensitive |
| IVF-Flat | High | Very good | Moderate | Exact within cells |
| DiskANN | SSD-based | Good at billion scale | Moderate | Beyond-RAM corpora |
| Exact (flat) | Raw size | Perfect, slow | Trivial | Small N, ground truth |

## Failure modes & traps

- **Filtered-search recall collapse** discovered in production because benchmarks were unfiltered; test at real selectivity.
- **Memory underestimation**: graph overhead, metadata, replicas, and rebuild headroom forgotten until OOM.
- **Shard fan-out tail latency**: slowest shard sets p99; replicate, timeout with partial results policy.
- **Delete tombstones accumulating**, degrading recall/latency until rebuild; schedule compaction.
- **Embedding dimension bloat**: 3072-dim vectors triple memory for marginal quality; evaluate smaller dims/quantisation.
- **Hot shard** from tenant skew; split whale tenants onto dedicated shards.
- Recall measured against exact results from a different embedding version — meaningless.

## Interview follow-ups

**Q: HNSW vs IVF-PQ — decide how?** A: Corpus size vs RAM budget, recall target, update rate, latency SLO; HNSW when it fits and latency rules, PQ+rerank when scale/cost rules.
**Q: Filtered search strategy?** A: Pre-partition by dominant filter (tenant), filter-aware traversal, adaptive over-fetch; validate recall under selectivity.
**Q: Scale to 10x vectors?** A: More shards, PQ/dimension reduction, tiered hot/cold indexes, recall budget renegotiation.
**Q: Updates and deletes at high rate?** A: Delta indexes + tombstones + periodic merge/rebuild; segment architecture like Lucene.
**Q: How do you measure recall in production?** A: Sampled queries run exact search offline as ground truth; track recall@k, latency, filter selectivity together.

## Operational notes

Benchmarking discipline separates credible designs from vendor numbers: build ground truth with exact search on representative queries including filters, then sweep index parameters to trace the recall-latency curve on your data distribution. Re-run after embedding model changes, corpus growth milestones, and filter-pattern shifts. Publish the operating point — recall, latency, memory per million vectors — as a service-level objective that product teams can plan around.

## Deep dive — derivations, edge cases and decision rules

ANN serving cost is set by memory traffic per query, and each index family trades that traffic differently. Exact search reads $N \cdot d$ values per query; HNSW instead visits a graph neighbourhood whose size grows with the search parameter $ef$ and layer structure, roughly logarithmic in $N$ for navigable graphs, so per-query traffic is governed by $ef$ and degree $M$ rather than corpus size — until recall targets force $ef$ up. IVF scans $nprobe/nlist$ of the corpus, so traffic is a chosen fraction of exact scan, and PQ compresses each vector to $m$ bytes so scanned traffic falls by the compression ratio while distance computation becomes table lookups. Filtered search breaks all three derivations: if a filter passes fraction $\sigma$ of vectors and search is post-filtered, effective candidates shrink by $\sigma$, so over-fetch must scale as $1/\sigma$ to hold recall:

$$T_{\mathrm{IVF}} \propto \frac{nprobe}{nlist} \cdot N \cdot m, \qquad k_{\mathrm{fetch}} \approx \frac{k}{\sigma}$$

At $\sigma = 0.001$ (one tenant in a thousand), post-filtering needs a thousandfold over-fetch, which is why partitioning by tenant or filter-aware traversal stops being an optimisation and becomes the design. Sharding adds a tail-latency derivation: query latency is the maximum over shards, so with $S$ shards each at p99 latency $t$, the probability at least one shard exceeds $t$ is $1 - 0.99^{S}$; at 32 shards that is about 27%, meaning shard p99 becomes roughly query p73, and per-shard latency targets must tighten as fan-out grows.

Second quantified example (hypothetical): a recommendation corpus of 250M vectors, 512 dimensions, recall@20 target 0.96, 5,000 queries/s. Raw FP16 vectors are 256 GB. HNSW with $M=24$ adds graph overhead of roughly 250M $\times$ 200 bytes, about 50 GB, totalling near 306 GB before metadata and replicas — sharded over 12 nodes at about 26 GB each, replicated twice for QPS and availability, 24 nodes. IVF-PQ with $m=64$ stores about 16 GB of codes, fitting one node, but hypothetical recall@20 is 0.88 without rerank; reranking top 400 candidates against FP16 vectors on SSD recovers 0.96 at added read latency. Sensitivity check: if dimension doubles to 1,024 after an embedding upgrade, raw size doubles to 512 GB and HNSW node count roughly doubles, while PQ code size can stay at 64 bytes with some recall loss — dimension choice is a fleet-size decision. If query rate doubles to 10,000/s, HNSW replicas double but shard count need not, whereas IVF scan cost per query makes CPU, not memory, the scaling term. If filter selectivity tightens tenfold, post-filter designs collapse first, before either index family's headline numbers move.

Edge cases beyond the usual list: graph indexes degrade under heavy delete-and-reinsert churn because tombstoned nodes still route traversal, lengthening paths until rebuild. Embedding drift after a model update makes old and new vectors incomparable, so recall measured during migration is meaningless unless indexes are versioned. Skewed query distribution creates hot regions of the graph or hot IVF cells, so average latency hides a suffering minority of queries. Quantisation codebooks trained on yesterday's corpus misrepresent new content clusters, quietly lowering recall for exactly the newest documents. Finally, returning approximate results without deterministic tie-breaking makes pagination and A/B comparisons unstable, surfacing as flaky product behaviour rather than search error.

Decision rules: if corpus fits RAM with replicas and latency SLO is tight, then choose HNSW because graph traversal minimises per-query traffic at high recall. If corpus is huge or dimension is large and recall target allows reranking, then choose IVF-PQ plus exact rerank because memory cost dominates. If filters are highly selective, then partition by the dominant filter or use filter-aware traversal, because over-fetch scaling defeats post-filtering. If fan-out exceeds about sixteen shards, then budget per-shard latency from the max-of-shards derivation and add hedged requests or partial-result timeouts, because tail latency is structural. If update and delete rates are high, then prefer segment-based IVF designs with scheduled compaction over a monolithic graph, because rebuild cost and tombstone decay govern operability.

### Sources

- [Efficient and Robust Approximate Nearest Neighbor Search Using Hierarchical Navigable Small World Graphs](https://arxiv.org/abs/1603.09320)
- [DiskANN: Fast Accurate Billion-point Nearest Neighbor Search on a Single Node](https://arxiv.org/abs/1907.01145)

## Cheat sheet

- ANN trades recall for speed; state recall@k target and tune ef/nprobe to it.
- Memory: N × dims × bytes + graph overhead; 100M×1024 FP16 ≈ 205 GB raw.
- HNSW for latency, IVF-PQ+rerank for scale/cost, DiskANN beyond RAM.
- Filtered search is the cliff: partition by tenant, filter-aware traversal, test selectivity.
- Shard + replicate; fan-out tail sets p99; delta indexes handle updates.
- Deletes tombstoned, compaction scheduled; whale tenants isolated.

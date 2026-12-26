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

## Cheat sheet

- ANN trades recall for speed; state recall@k target and tune ef/nprobe to it.
- Memory: N × dims × bytes + graph overhead; 100M×1024 FP16 ≈ 205 GB raw.
- HNSW for latency, IVF-PQ+rerank for scale/cost, DiskANN beyond RAM.
- Filtered search is the cliff: partition by tenant, filter-aware traversal, test selectivity.
- Shard + replicate; fan-out tail sets p99; delta indexes handle updates.
- Deletes tombstoned, compaction scheduled; whale tenants isolated.

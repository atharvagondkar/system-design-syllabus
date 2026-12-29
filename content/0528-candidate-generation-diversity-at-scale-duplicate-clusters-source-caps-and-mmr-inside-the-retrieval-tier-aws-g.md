---
title: 'Candidate-generation diversity at scale: duplicate clusters, source caps and MMR inside the retrieval tier (AWS/GCP/Azure)'
group: 17 · Latest AI systems design
order: 528
---

# Candidate-generation diversity at scale: duplicate clusters, source caps and MMR inside the retrieval tier (AWS/GCP/Azure)

> Advanced RAG hybrid search · System Design

## Definition

Candidate-generation diversity at scale is the architecture for ensuring the pool handed to reranking contains distinct evidence, not copies, when retrieval is sharded, permissioned and latency-bound. Its components are index-time near-duplicate cluster ids with representative election, query-time per-document and per-source caps enforced at shard merge, and maximal marginal relevance (MMR) selection over the fused BM25+dense candidate list — placed after ACL filtering and fusion, before cross-encoder reranking. It is distinct from context packing after retrieval: packing chooses among reranked passages for the prompt, while candidate diversity decides what the reranker is allowed to see at all. At scale the failure compounds, because each shard returns its own copies of the same replicated ticket or versioned manual section, and a naive merge multiplies redundancy by fan-out.

> Evidence note: seed post by Sujan Kumar Reddy Vuyyuru, 2026-12-27 (hybrid BM25+dense, RRF, rerank, dedupe, ACL); creator claims author-claimed/unverified. Hypothetical numbers labelled. Verify cloud service specifics before building.

## Intuition

A retrieval tier is a budget-allocation system: shard fan-out, pool depth, rerank depth and context tokens are all finite, and duplicates spend every budget without adding evidence. The design question is where each diversity mechanism lives so it is correct under sharding, permissions and updates. Cluster identity is a property of the corpus, so it belongs in ingestion; caps are a property of a query's pool, so they belong at merge; MMR is a graded trade-off over fused relevance, so it belongs after fusion with a bounded pool. Permissions cut across all three: diversifying before ACL filtering wastes slots on restricted copies and leaks their existence through counts, so the authorized pool is the only pool diversity ever sees.

## How it works / Formal framework

- **Index-time clustering and representative election.** Ingestion assigns cluster ids via MinHash/shingle signatures for near-exact copies and embedding similarity for paraphrased copies, elects a representative by authority and freshness (current manual over ticket copy), and stores cluster id, source type, tier, effective dates and ACLs as chunk metadata. Updates, deletes and revocations re-elect representatives and propagate to both BM25 and dense indexes and caches; a deleted representative must not leave its cluster headless.
- **Shard-local oversampling, global caps at merge.** Each shard returns more than its share (oversample factor set by duplicate rate), merge enforces per-document, per-source and per-cluster caps globally, and cap arithmetic accounts for fan-out: with 8 shards and a per-document cap of 2, shard-local caps alone would admit 16 copies. Track cap-hit rate and duplicate share per tenant as tier health metrics.
- **MMR with a latency budget.** MMR over the fused list is $O(\text{pool} \times \text{selected})$ similarity computations on precomputed embeddings; bound pool size, vectorise, or fall back to caps-only on the hot path when p95 budget is tight. Lambda can vary by query class — identifier queries relevance-heavy, exploratory queries diversity-heavy — routed by detected query shape.
- **Placement and order of operations.** Identity and group resolution, ACL-filtered BM25 and dense arms in parallel, fusion (weighted RRF or convex combination tuned on slices), diversity selection (cluster dedupe, caps, MMR), cross-encoder rerank, authority/effective-date gating, context packing, cited-or-abstain generation. Every reordering breaks something named: rerank before dedupe wastes the model on copies; diversity before ACL leaks; packing before authority gating cites stale sources.
- **Selectivity-aware ACL interaction.** Restricted users have small authorized sets; caps must not starve them further, and in-index filtered ANN degrades at low selectivity, so choose materialized authorized-ID pushdown versus in-index filtering by estimated selectivity and slice Recall@k by selectivity band. Denied counts and duplicate counts of restricted material stay server-side.

$$ \text{pool} = \text{MMR}_{\lambda}\big(\text{caps}\big(\text{cluster-dedupe}\big(\text{fuse}(\text{BM25}_{ACL}, \text{dense}_{ACL})\big)\big)\big) \;\rightarrow\; \text{rerank} \;\rightarrow\; \text{authority gate} \;\rightarrow\; \text{pack} $$

Capacity reasoning follows the same chain: size per-arm pools and oversampling from measured duplicate rate, MMR pool from p95 latency budget, rerank depth from the depth-quality curve, and context tokens from citation needs — each stage's budget justified by a measured curve, not a round number.

## Diagram

```text
Ingestion: parse/chunk -> cluster ids + representative election
           metadata: source tier, dates, applicability, ACLs
                    |                         |
              BM25 index                 dense index (sharded)
                    |                         |
Query -> identity/groups -> ACL-filtered arms in parallel
                    |                         |
                    +------ fusion (weighted RRF / convex)
                                      |
                    shard merge: cluster dedupe (1 rep)
                    per-document / per-source caps (global)
                    MMR selection (bounded pool, lambda by slice)
                                      |
                    cross-encoder rerank -> authority/date gate
                                      |
                    context packing -> cited-or-abstain answer
Observability: duplicate share, cap-hit rate, distinct sources,
               Recall@k by ACL selectivity band, p95 per stage
```

## Worked example

Hypothetical numbers, labelled as such: 100 QPS, 8 shards, per-arm pools of 80, fused pool 120, rerank depth 50. Measured duplicate share is a hypothetical 38%, so shards oversample 1.6x, merge enforces cluster cap 1 and per-document cap 2, MMR with lambda 0.7 selects 50 from 120 in a hypothetical 6ms on precomputed embeddings, and distinct sources per answer rise from 4.1 to 7.8 while identifier Recall@10 rises 0.74 to 0.86 and p95 retrieval latency grows 18ms. Restricted-tenant recall is sliced separately and holds because caps apply after ACL filtering with authorized-ID pushdown at low selectivity. Numbers invented; placement, merge-time caps and selectivity slicing are the lesson.

## Comparisons & trade-offs

| Approach | Wins when | Loses when |
| --- | --- | --- |
| No diversity stage | Clean corpus, single shard | Duplicates starve pool; fan-out multiplies copies |
| Index-time cluster dedupe only | Near-exact replication dominates | Paraphrased redundancy, per-query source imbalance |
| Caps at merge only | Cheap, predictable, auditable | Crude trade-off, no graded relevance/diversity |
| Full caps + MMR | Messy corpus, latency budget exists | Tuning and latency complexity |

## Traps

- Enforcing caps shard-locally and admitting fan-out times the cap after merge.
- Diversifying before ACL filtering, wasting slots and leaking restricted-copy counts.
- Electing cluster representatives by score instead of authority/freshness, then citing a ticket over the manual.
- Unbounded MMR pool quietly eating the p95 budget as corpus and fan-out grow.
- Aggregate recall dashboards hiding restricted-tenant starvation.

## Follow-ups

**1. Where do cluster ids live and how do they update?** Ingestion-assigned metadata in both indexes; updates/deletes/revocations re-elect representatives and invalidate caches under a freshness SLO.

**2. How do caps interact with shard fan-out?** Oversample per shard by measured duplicate rate, enforce caps globally at merge, monitor cap-hit rate per tenant.

**3. MMR latency at high QPS?** Bound pool, precompute embeddings, vectorise similarity, caps-only fallback on the hot path; budget MMR inside stage-level p95.

**4. Restricted users get worse answers — why?** Low ACL selectivity degrading filtered ANN plus caps starving a small authorized pool; slice recall by selectivity, push down authorized IDs, order diversity after ACL.

**5. What metrics prove the tier is healthy?** Duplicate share, distinct sources per answer, cap-hit rate, gold-passage survival, Recall@k by query class and selectivity band, stale-source citation rate, per-stage p95.

## Deployment — AWS / GCP / Azure

- **AWS:** OpenSearch for BM25 + k-NN hybrid with metadata filtering, Lambda or ECS selection service for caps/MMR at merge, SageMaker endpoint for cross-encoder reranking, S3 + Step Functions ingestion with cluster-id assignment; verify specifics.
- **GCP:** Vertex AI Search or AlloyDB with pgvector for hybrid arms, Cloud Run merge/selection service, Vertex AI reranking, Dataflow ingestion; verify specifics.
- **Azure:** Azure AI Search hybrid retrieval with security trimming, Container Apps selection service, Azure ML reranker endpoint, Azure Data Factory ingestion; verify specifics.

## Mastery check

Size the tier for 100 QPS and 8 shards: per-arm pools, oversample factor from a stated duplicate rate, merge caps, MMR pool and lambda by query class, rerank depth, and the p95 budget split across ACL resolution, fusion, diversity and rerank — with the slice metrics that would catch restricted-tenant starvation.

## Sources

- Seed post, Sujan Kumar Reddy Vuyyuru, 2026-12-27 — https://lnkd.in/p/duFyEhSJ (author-claimed/unverified)
- Ashish C Singh, RBAC failure modes and dual-path planner — https://www.linkedin.com/posts/ashishcsingh_aiagentorg-the-central-hub-for-the-ai-activity-7536604504503320577-6nrD (numbers author-claimed/unverified)
- Patel et al., ACORN: Performant and Predicate-Agnostic Search Over Vector Embeddings and Structured Data — https://arxiv.org/html/2403.04871v1
- Carbonell & Goldstein, The Use of MMR, Diversity-Based Reranking, SIGIR 1998 — https://doi.org/10.1145/290941.291025

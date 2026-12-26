---
title: Search and vector per cloud: OpenSearch vs Agent Search/Vector Search vs Foundry IQ (Azure AI Search)
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 442
---
# Search and vector per cloud: OpenSearch vs Agent Search/Vector Search vs Foundry IQ (Azure AI Search)

> 18.3 Data, messaging & edge per cloud · Priority P1

## Definition

Search and vector platforms per cloud — Amazon OpenSearch Service, GCP Agent Search / Vector Search and Agent Retrieval, Foundry IQ (Azure AI Search) — provide keyword (BM25), vector (ANN) and hybrid retrieval with filtering, ranking and, increasingly, agentic retrieval features. They are the retrieval layer for enterprise search and RAG, where relevance, ACL filtering and freshness matter as much as raw recall.

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           |   OpenSearch vs Agent Search/Vector    |
           | Search vs Foundry IQ (Azure AI Search) |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

Modern retrieval is hybrid by default: lexical search nails exact terms, codes and names; dense vectors capture paraphrase and semantics; a reranker arbitrates. The platform choice decides how much of that pipeline — chunking, embedding, hybrid fusion, semantic ranking, ACL trimming — is managed versus assembled by you.

## How it works

- **OpenSearch Service**: managed OpenSearch clusters/serverless collections; BM25, k-NN vector search (HNSW/IVF, Lucene/FAISS engines), hybrid query with score normalisation, neural sparse search, ML commons for embedding/rerank models, fine-grained access control, cross-cluster replication. You own index design, shard sizing and relevance tuning; serverless reduces cluster ops.
- **GCP**: Vector Search (formerly Vertex AI Vector Search) is a dedicated ANN service (ScaNN-based, billion-scale, streaming updates, hybrid sparse+dense endpoints), and Agent Retrieval (formerly Vertex AI Vector Search 2.0) is its collections-based successor; Agent Search (formerly Vertex AI Search) is the managed enterprise-search/RAG layer with connectors, chunking, grounding and citations; AlloyDB/pgvector and BigQuery vector search cover in-database needs.
- **Foundry IQ (Azure AI Search)**: integrated vectorisation (chunking + embedding skills in indexers), hybrid search with Reciprocal Rank Fusion, semantic ranker (L2 reranking with captions/answers), agentic retrieval (query planning across sources), skillsets for enrichment; Foundry IQ positions it as the knowledge layer for agents. Security trimming via ACL fields and Entra ID integration patterns.

Index design fundamentals: chunk size/overlap, embedding dimension vs recall/cost, metadata fields for filtering (tenant, ACL groups, date, source), analyser choice for lexical fields (language, synonyms, stemming), and refresh/freshness pipeline. Vector memory maths drives node sizing:

```
vector_memory ≈ vectors × dimensions × bytes_per_dim × graph_overhead(1.2–1.5×)
example: 50M × 1024 × 2 bytes (fp16) ≈ 102 GB → shard/replicate accordingly; quantisation (int8/binary) cuts 2–16× at recall cost
```

Relevance engineering: golden query sets with judged results, NDCG/recall@k per slice, A/B or interleaving tests for ranking changes, click/feedback logging with position-bias awareness. ACL filtering inside the query (pre-filter) is mandatory for enterprise corpora; post-filtering leaks and starves results.

Operational concerns mirror databases: index backups/snapshots, blue-green reindexing via aliases, capacity planning for merge/compaction load, and query timeouts/circuit breakers so one expensive query cannot degrade the cluster. Hybrid search tuning is empirical: fusion weights, reranker depth and chunking strategy are tuned against judged sets per corpus, and changes roll out with interleaving or A/B measurement. Logging queries, results shown and clicks (with privacy review) creates the training data for learning-to-rank and the evidence base for relevance regressions.

## Worked example

Hypothetical support-knowledge RAG: 8M articles/tickets → 40M chunks, 1024-dim embeddings, hybrid retrieval, ACL by product entitlement. OpenSearch sizing: vectors 40M × 1024 × 2 B ≈ 82 GB, plus BM25 index and doc store — plan ~250 GB across data nodes with replicas, or serverless collection with OCU scaling. Query path: BM25 + k-NN pre-filtered by entitlement bitmap, RRF fusion top 50, cross-encoder/semantic rerank top 8, citations from stored spans. Freshness: ticket updates stream in under 5 minutes; deletions tombstoned immediately. Evaluation: 500 judged queries, recall@50 and NDCG@10 tracked per product line; embedding model change requires reindex plan and dual-index cutover.

## Comparisons & trade-offs

| Dimension | OpenSearch | Vector Search / Agent Retrieval / Agent Search | Foundry IQ (Azure AI Search) |
|---|---|---|---|
| Model | Cluster/serverless search engine | ANN service + managed RAG search | Managed search + semantic ranker |
| Hybrid | BM25 + k-NN, score fusion | Sparse+dense endpoints; managed grounding | RRF hybrid + L2 semantic ranking |
| Ingestion help | Ingestion pipelines, ML commons | Connectors, auto chunk/embed | Indexers, skillsets, integrated vectorisation |
| ACL trimming | FGAC, filter queries | Data store ACLs | Security filters, Entra patterns |
| Ops burden | Highest (tuning) | Lowest for managed search | Low–medium |

## Failure modes & traps

Vector-only retrieval missing exact SKUs/error codes; chunking destroying table/code structure; ACL post-filtering; embedding model drift without reindex plan; shard sizing by document count instead of vector memory; relevance changes shipped without judged evaluation; synonyms/analysers ignored for domain jargon; index freshness SLAs undefined so stale answers erode trust.

## Interview follow-ups

**Q: Dedicated vector DB vs search platform vs pgvector?** A: pgvector for moderate scale beside transactional data; search platforms when hybrid/ACL/facets matter; dedicated ANN for billion-scale pure vector workloads.

**Q: Quantisation trade-offs?** A: int8/binary scalar quantisation shrinks memory and speeds search; validate recall@k on golden sets, rescore top candidates with full vectors.

**Q: Multi-tenant isolation?** A: Filter-enforced tenancy for most, index-per-tenant for strict isolation; test cross-tenant leakage explicitly in CI.

**Q: Reranker placement?** A: After fusion on top 30–100 candidates; latency budget decides model size; cache rerank results for repeated queries.

**Q: Freshness vs cost?** A: Streaming updates for hot sources, micro-batch for the rest; measure ingest lag as an SLO with alerts.

## Cheat sheet

- Hybrid BM25 + vector + rerank is the default; ACL pre-filter always.
- Size by vector memory: vectors × dims × bytes × overhead.
- OpenSearch = control; Agent Search/Foundry IQ = managed RAG plumbing.
- Judged query sets and NDCG/recall gates for every ranking change.
- Embedding upgrades mean reindex + dual-index cutover.

## Primary sources


- AWS Documentation, Choosing an AWS compute service (EC2, Lambda, ECS/EKS, Fargate, Batch): https://docs.aws.amazon.com/decision-guides/latest/decision-guides/choosing-aws-compute-service.html?tag=sekin0c-20
- Google Cloud Documentation, Gemini Enterprise Agent Platform name changes (Vertex AI -> Agent Platform, Agent Engine -> Agent Runtime, Vertex AI Search -> Agent Search, Vector Search 2.0 -> Agent Retrieval): https://cloud.google.com/gemini-enterprise-agent-platform/vertex-ai-name-changes
- Microsoft Learn, What is Foundry IQ? (Azure AI Search is now Foundry IQ; agentic retrieval): https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/what-is-foundry-iq

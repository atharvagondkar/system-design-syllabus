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

## Deep dive — derivations, edge cases and decision rules

### HNSW search effort trades recall for latency measurably

Approximate nearest-neighbour indexes such as HNSW (OpenSearch k-NN, Azure AI Search, Vector Search) navigate a proximity graph; the search-time parameter $ef$ controls how many candidates are explored. Empirically, recall rises logarithmically with $ef$ while latency rises near-linearly:

$$\text{recall}(ef) \approx 1 - a\,e^{-b \ln ef}, \qquad T_{query} \approx c \cdot ef \cdot d$$

where $d$ is embedding dimension and $c$ absorbs hardware constants. Doubling dimension therefore doubles distance-computation cost at fixed recall, which is why dimension reduction or quantisation is a latency lever, not only a memory lever. Hybrid fusion adds its own maths: Reciprocal Rank Fusion scores a document as $\sum_i 1/(k + rank_i)$ with $k$ near $60$, deliberately ignoring raw BM25 and cosine scales; that robustness is valuable, but it also means a document ranked first lexically and absent vectorially can outrank one ranked fifth in both, which may or may not match your relevance judgement. Pre-filtering by ACL changes effective corpus size per user, so recall measured on an unfiltered golden set overstates what a restricted user experiences.

### Second example: legal contract discovery

Imagine a hypothetical law-firm corpus of $2.4$ million contracts chunked into $96$ million passages, embedded at $1536$ dimensions, searched by $800$ lawyers with matter-level ACLs. Full-precision fp32 vectors alone need $96\text{M} \times 1536 \times 4 \approx 590$ GB; fp16 halves that to $295$ GB, and int8 scalar quantisation quarters it to about $147$ GB before graph overhead of roughly $1.3\times$. Sensitivity: moving to a $768$-dimension model at int8 drops vector memory to about $74$ GB and roughly halves distance-computation latency, but if judged recall@50 falls from $0.94$ to $0.89$ on clause-finding queries, the smaller model is a false economy for discovery work where a missed clause has legal cost. The operating point chosen might be fp16 with $ef=200$ for interactive search (p95 $180$ ms) and a rescoring pass over the top $200$ candidates with full vectors, while batch due-diligence jobs run $ef=800$ overnight. ACL pre-filtering by matter typically shrinks the candidate set to under $2\%$ of the corpus, so per-matter indexes or filtered graph traversal must be benchmarked with realistic ACL selectivity, not the full corpus.

### Where retrieval quietly fails

Chunking contracts at fixed token counts splits defined terms from their definitions, so retrieval returns the usage without the meaning. Synonym and analyser gaps hide exact defined terms that BM25 should have caught. Embedding-model upgrades mixed into one index create two incompatible vector spaces whose distances are meaningless relative to each other. Semantic rerankers trained on web text can demote terse regulatory language. Deletion tombstones that lag behind source systems keep privileged documents retrievable after a matter closes, which is a compliance incident, not a relevance bug.

### Decision rules

- If recall@50 on judged queries drops more than $2$ points after quantisation, then rescore with full-precision vectors or revert quantisation for that corpus.
- If ACL selectivity routinely leaves under $5\%$ of documents visible, then benchmark and possibly index per tenant/matter rather than trusting global-index recall numbers.
- If p95 latency exceeds budget while recall has headroom, then lower $ef$ before shrinking the embedding model; it is reversible per query.
- If exact identifiers (SKUs, clause numbers, error codes) matter, then require hybrid BM25 plus vector retrieval; vector-only is disqualified.

Evaluation discipline is the difference between a search platform and a demo. Maintain a judged set of at least a few hundred queries per major corpus, refreshed as documents and user language drift, and gate index or model changes on recall and NDCG movement per slice — language, document type, ACL class — rather than a single average. Averages hide the regression that matters: overall NDCG can rise while recall for safety-critical procedures falls. Log zero-result queries weekly; they are a free source of synonym, chunking, and content-gap fixes that no offline metric surfaces.

### Sources

- [Amazon OpenSearch Service k-NN search](https://docs.aws.amazon.com/opensearch-service/latest/developerguide/knn.html)
- [Azure AI Search vector search overview](https://learn.microsoft.com/en-us/azure/search/vector-search-overview)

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

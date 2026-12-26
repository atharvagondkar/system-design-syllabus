---
title: RAG deployment per cloud: ingestion, vector/search, grounding services
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 469
---

## Definition

RAG deployment per cloud is the production architecture for retrieval-augmented generation: ingestion pipelines that chunk and embed documents, a vector or hybrid search index, retrieval with access control, and grounded generation with citations. Managed options include Bedrock Knowledge Bases on AWS, Agent Search (formerly Vertex AI Search) and RAG Engine on GCP, and Foundry IQ (Azure AI Search) grounding on Azure; the alternative is assembling your own pipeline with a vector database such as OpenSearch, pgvector, or a dedicated store. The deployment questions are where documents live, how fresh the index is, how permissions are enforced at retrieval time, and how deletions propagate.

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           |  ingestion, vector/search, grounding   |
           |                services                |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

A RAG demo indexes a folder of PDFs; a RAG product indexes a living corpus with permissions, versions, and deletions. The hard parts are rarely the embedding model. They are the document that was updated but whose old chunks still answer questions, the restricted document retrieved for the wrong employee, and the connector that silently stopped syncing three weeks ago. Deployment design is mostly data engineering with a model at the end.

## How it works / Formal theory

The pipeline: source connectors (object storage, SharePoint, Confluence, databases) emit change events; documents are parsed, chunked with metadata (source, owner, ACL, version, timestamp), embedded, and indexed. Serving: query is embedded, hybrid retrieval combines vector similarity with keyword BM25, filters enforce ACL and freshness, a reranker orders candidates, and the top chunks enter the prompt with citation markers.

Freshness and scale maths:

```text
index_lag        = connector_poll_interval + parse/embed queue time
storage_bytes    = chunks x (dimensions x bytes_per_dim + metadata)
reembed_cost     = corpus_tokens x embedding_price  (on model change)
recall_at_k      = relevant chunks in top k / total relevant chunks
```

Hypothetical scale: 2M documents averaging 8 chunks is 16M chunks; at 1,536 dimensions in float32 that is about 98 GB of raw vectors before index overhead, which pushes design toward quantisation, sharding, or a managed index. ACL enforcement must happen inside retrieval as a filter, not after generation, because post-filtering both leaks through citations and starves results. Deletion and update paths need tombstones and re-indexing SLAs, and embedding-model upgrades require dual-index migration with eval comparison before cutover.

Per cloud, managed grounding services bundle connectors, chunking, and index operations; self-assembled pipelines buy control over chunking, hybrid ranking, and ACL models at the cost of operating the index.

## Worked example

Hypothetical: an internal assistant over 400k documents with per-team permissions. Ingestion uses change feeds from the document store, chunking at roughly 800 tokens with overlap, metadata carrying ACL group IDs. Retrieval filters by the requester's groups inside the search query, hybrid BM25 plus vector, rerank top 50 to top 6. Freshness SLO: updates searchable within 15 minutes; deletions within 1 hour, verified by a synthetic canary document inserted and deleted daily. Eval set of 500 questions with known source documents gates every chunking or embedding change; recall@6 and citation accuracy are the headline metrics, not vibes from five demo questions.

## Comparisons & trade-offs

| Approach | Operates | Control | Fits |
|---|---|---|---|
| Bedrock Knowledge Bases | AWS connectors, chunking, index | Medium, AWS data sources | AWS estates, fast start |
| Agent Search / RAG Engine | Google connectors, grounding | Medium, Google data estate | GCP estates, enterprise search |
| Foundry IQ + Microsoft Foundry | Index, hybrid ranking, semantic ranker | High for search tuning | Azure estates, permission-rich corpora |
| Self-assembled (pgvector/OpenSearch) | Everything | Full chunking/ACL/ranking control | Custom ranking, portability, cost at scale |

Managed services win on time-to-first-answer; self-assembly wins when ranking quality, ACL semantics, or unit cost at large corpus scale becomes the differentiator.

## Failure modes & traps

- ACLs applied after retrieval, leaking restricted content into prompts, citations, or logs.
- Stale chunks: updated documents appended without removing prior versions, so answers cite superseded policy.
- Connector silent failure; index freshness decays while the assistant confidently answers from last month.
- Chunking that splits tables and headings from their context, destroying retrievability of exactly the facts users ask about.
- Embedding model swapped without re-indexing or eval, quietly degrading recall.
- No deletion path for GDPR or retention requests across index, caches, and logs.

## Interview follow-ups

**Q: Managed knowledge base or your own pipeline?** A: Managed for speed and standard connectors; own pipeline when chunking, ACL semantics, hybrid ranking, or corpus-scale cost needs control.

**Q: How do you enforce permissions?** A: ACL metadata on every chunk, filtered inside the retrieval query using the requester's groups; never post-filter after generation.

**Q: How fresh is the index and how do you know?** A: Change-feed ingestion with a lag SLO, monitored per connector, plus canary documents proving insert, update, and delete propagation.

**Q: How do you upgrade the embedding model?** A: Dual-index, backfill embeddings, compare recall and citation accuracy on the eval set, then cut over with rollback retained.

**Q: Why hybrid search?** A: Vector search misses exact identifiers and rare terms; BM25 catches them. Fusion plus reranking beats either alone on enterprise corpora.

## Cheat sheet

- RAG production = ingestion, ACL-filtered retrieval, freshness, deletion, evals.
- Filter permissions inside the query, never after generation.
- Storage: chunks x dimensions x bytes; quantise or shard at scale.
- Canary documents prove insert/update/delete propagation daily.
- Gate chunking and embedding changes on recall@k and citation accuracy.

## Primary sources


- AWS Documentation, Amazon Bedrock AgentCore overview (Harness, Runtime, Gateway, MCP/A2A): https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/what-is-bedrock-agentcore.html
- AWS Documentation, Agentic AI Lens guardrails/evaluations (Bedrock Guardrails, AgentCore Evaluations/Observability): https://docs.aws.amazon.com/wellarchitected/latest/agentic-ai-lens/agentsec04-bp01.html
- Google Cloud Documentation, Gemini Enterprise Agent Platform name changes (Vertex AI -> Agent Platform, Agent Engine -> Agent Runtime, Vertex AI Search -> Agent Search, Vector Search 2.0 -> Agent Retrieval): https://cloud.google.com/gemini-enterprise-agent-platform/vertex-ai-name-changes
- Google Cloud Documentation, Configure Model Armor on a gateway (Agent Gateway guardrails): https://cloud.google.com/gemini-enterprise-agent-platform/govern/configure-model-armor
- Microsoft Learn, Microsoft Foundry capability reference (models, agents, observability, guardrails): https://learn.microsoft.com/en-us/azure/foundry/concepts/capability-reference
- Microsoft Learn, What is Foundry IQ? (Azure AI Search is now Foundry IQ; agentic retrieval): https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/what-is-foundry-iq
- Model Context Protocol, Architecture overview (host/client/server, `server/discover`, deprecations): https://modelcontextprotocol.io/docs/draft/learn/architecture
- Model Context Protocol Blog, The 2026-07-28 Specification (stateless core, MRTR, Tasks extension, CIMD/DCR, deprecations): https://blog.modelcontextprotocol.io/posts/2026-07-28/
- Agent2Agent Protocol Specification (latest released 1.0.0; Agent Card, operations, bindings, task states): https://a2a-protocol.org/dev/specification/
- Agent2Agent Protocol Specification 0.3.0 (legacy method/state names, for migration contrast): https://a2a-protocol.org/v0.3.0/specification/

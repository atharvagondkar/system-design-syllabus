---
title: Case: design a RAG platform v2 (hybrid + agentic + citations)
group: 17 · Latest AI systems design
order: 419
---
# Case: design a RAG platform v2 (hybrid + agentic + citations)

> 17.9 Latest AI case playbooks · Priority P0

## Prompt and objective

Design an enterprise RAG platform serving 50,000 employees over 20M documents (wikis, tickets, code, PDFs, chat exports), where every answer carries verifiable citations, respects source ACLs, reflects edits within 15 minutes, and handles multi-hop questions ("which services owned by teams that migrated off X still page on Y?"). Constraints: p95 answer latency under 6s for simple queries, 20s for agentic ones; no answer may cite a document the asker cannot open; cost target under $0.05 per answered query at 200k queries/day (hypothetical scale).

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| documents + ACLs   |     | hybrid/agentic     |     | grounded answer +  |
|                    | --> | retrieval          | --> | citations          |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- eval + freshness ----+
```

## Clarifying questions to ask first

- Corpus mix and churn: how many documents change daily, and are deletions/ACL revocations in the freshness SLA or only additions?
- Identity source: SSO groups synced how often? Are ACLs document-level, space-level, or row-level?
- Answer contract: must the system abstain when evidence is weak, and what citation granularity — document, chunk, or sentence span?
- Query mix: percentage simple lookup vs multi-hop vs summarisation; languages; expected peak QPS.
- Model policy: hosted API allowed for employee data, or VPC/self-hosted only? Data residency regions?

## Structure of the answer

Walk five planes: ingestion (connectors → parse → chunk → embed → index, with ACL metadata), retrieval (hybrid lexical+dense, ACL pre-filter, rerank), reasoning (router: single-shot vs agentic loop with a step budget), generation with citation binding and verification, and the eval/feedback plane that gates every index or prompt change. State the non-negotiable early: permission filtering happens before ranking, never as a post-filter on generated text.

## Quantified model solution

Ingestion: connectors emit change events (CDC/webhooks) into a queue; a parser normalises to text plus structure (headings, tables, code fences); chunking is structure-aware at 400–800 tokens with 10–15% overlap, parent sections stored separately for context expansion. Each chunk row carries `doc_id, version, acl_group_ids[], updated_at, source_uri, span_offsets`. Embedding model dimension 1,024–3,072; store vectors in a sharded ANN index (HNSW, efSearch tuned for recall@50 ≥0.95 against brute force on a sample).

Hypothetical maths: 20M docs × 6 chunks avg = 120M chunks. At 1,536 dims × 2 bytes (fp16) = 3 KB/vector → 360 GB raw, ~500 GB with graph overhead; shard by tenant/space across ~16 nodes. Daily churn 1% = 1.2M chunks re-embedded; at 5,000 chunks/s batch embedding that is 4 minutes of pipeline capacity — freshness is a queueing problem, not a compute one, so budget p95 ingest lag and alert at 10 minutes.

Retrieval: query rewrite (expand acronyms from a glossary), then parallel BM25 and dense search, each pre-filtered by the asker's group IDs (bitmap/roaring filter inside the index, not after top-k). Fuse with reciprocal rank fusion, `score = Σ 1/(60 + rank_i)`, take top 50, cross-encoder rerank to top 8, expand to parent sections capped at ~6k tokens. Router sends multi-hop or low-confidence queries to an agent loop: plan sub-questions, retrieve per hop, max 4 hops / 12 tool calls, each hop ACL-filtered identically.

Generation: the model must emit claims tagged with chunk IDs; a verifier checks each cited span actually supports the claim (entailment model or LLM judge on sampled traffic, deterministic span-existence check on all traffic). Unsupported claims are stripped or trigger one regeneration; if top rerank score < threshold (tuned, e.g. 0.35), abstain with "not found in sources you can access" — wording that neither confirms nor denies restricted documents exist.

Cost per query (hypothetical): embedding+rerank $0.001, generation 7k in / 600 out tokens at mid-tier prices ≈ $0.01–0.02, agentic queries 3–5× that; blended under $0.05 requires routing ≥70% single-shot and caching stable-core answers (CAG-style preloaded context for the top 500 policy docs, refreshed on change).

## Two alternates, and when each wins

**Managed search + hosted models** (e.g. a cloud vector/search service plus API LLM): wins when time-to-value and ops headcount dominate and data can leave the VPC. **Self-hosted open models + own index**: wins under strict residency, very high query volume where per-token pricing dominates, or when embedding/reranker fine-tuning on internal jargon is the differentiator. A hybrid — self-hosted retrieval, hosted generation with redaction — is common but adds a trust boundary to audit.

## Scaling and cloud mapping

Scale ingestion workers and index shards independently; cache query embeddings and ACL group expansions (TTL 60s, invalidated on group change). AWS: S3 raw store, OpenSearch Serverless or pgvector on Aurora, Bedrock models, SQS/Kinesis for change events. GCP: Cloud Storage, Vector Search / Agent Retrieval (formerly Vertex AI Vector Search 2.0) / AlloyDB, Gemini, Pub/Sub. Azure: Blob/ADLS, Foundry IQ (Azure AI Search), Foundry Models, Event Hubs. Keep the ACL filter and citation verifier in your own service layer on every cloud — that logic is the product.

## Traps

Post-filtering ACLs after retrieval (leaks via ranking and starves results); chunking tables/code as prose; treating freshness as batch-nightly; citations that point to whole documents; evaluating only answer quality, not retrieval recall per source; letting the agent loop browse without a budget; ignoring deleted-document tombstones in caches.

## Interview follow-ups

**Q: A revocation must take effect in 60 seconds. How?** A: ACL changes are high-priority events on a separate lane; index filter bitmaps update in place, answer cache keyed by group-set hash is invalidated, and in-flight generations re-check ACLs before returning citations.

**Q: Recall is fine overall but terrible for code search.** A: Split indexes by modality with code-specific chunking (AST-aware) and embeddings; route by intent; measure recall@k per corpus slice, not globally.

**Q: How do you prove citations are faithful?** A: Span-level entailment checks, sampled human audit, and a golden set where the correct citation is known; report citation precision/recall as release gates.

**Q: When does agentic retrieval hurt?** A: Simple lookups — extra hops add latency, cost and drift. Route by predicted complexity and require each hop to add new evidence.

**Q: Embedding model upgrade?** A: Dual-index, shadow-evaluate on golden queries, cut over by alias; never mix vector spaces in one index.

## Rubric and 60–90s closing

Strong answers quantify chunks, index size and cost/query, put ACLs inside retrieval, bind citations to spans with verification, and gate changes on retrieval evals. Close: "Hybrid ACL-filtered retrieval, rerank, a budgeted agent only for multi-hop, span-verified citations with abstention, and freshness treated as a queueing SLA — that is the platform; models and vector stores are swappable parts."

## Primary sources


- AWS Documentation, Choosing an AWS compute service (EC2, Lambda, ECS/EKS, Fargate, Batch): https://docs.aws.amazon.com/decision-guides/latest/decision-guides/choosing-aws-compute-service.html?tag=sekin0c-20
- Google Cloud Documentation, Select a managed container runtime environment (Cloud Run incl. functions, GKE Autopilot): https://cloud.google.com/architecture/select-managed-container-runtime-environment
- Microsoft Learn, Comparing AKS with other Azure container options (AKS Automatic, Container Apps, Functions): https://learn.microsoft.com/en-us/azure/aks/compare-container-options-with-aks
- Google Cloud Documentation, Gemini Enterprise Agent Platform name changes (Vertex AI -> Agent Platform, Agent Engine -> Agent Runtime, Vertex AI Search -> Agent Search, Vector Search 2.0 -> Agent Retrieval): https://cloud.google.com/gemini-enterprise-agent-platform/vertex-ai-name-changes
- Microsoft Learn, What is Foundry IQ? (Azure AI Search is now Foundry IQ; agentic retrieval): https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/what-is-foundry-iq

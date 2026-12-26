---
title: Search / typeahead family
group: 16 · Case playbooks & pattern recognition
order: 323
---
# Search / typeahead family

## Prompt, objective, constraints
Design search with typeahead/autocomplete: as users type, suggest completions within tens of milliseconds; on submit, return ranked results. Objective: prefix data structures, index architecture, ranking signals, and caching under extreme read skew. Constraints: typeahead latency budget ~50-100 ms end-to-end, suggestions must be safe and fresh enough for trending queries, and full search must handle relevance, filters, and zero-result cases.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| query prefix       |     | typeahead          |     | sharded search     |
|                    | --> | trie/cache         | --> | index              |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- click logs -> ranking ----+
```

## Clarifying questions
Corpus type and size (web, products, internal docs)? Query volume and languages? Personalisation allowed? Freshness: how fast must new items/trending terms appear? Filters/facets and sorting? Safety/policy filtering for suggestions? Typo tolerance expectations?

## Structure
Offline: crawl/ingest → document processing → inverted index shards + suggestion index built from query logs and corpus terms. Online typeahead: edge/API cache → trie/prefix service sharded by prefix → ranking by popularity, recency, personalisation → safety filter. Online search: query understanding (spell, intent) → shard fan-out → merge/rank (BM25 + ML re-rank) → facets, snippets, result page cache for head queries.

## Quantified model solution
Hypothetical: 100M documents, 50k search QPS peak, typeahead at 5× search volume = 250k QPS because every keystroke (debounced) is a request. Typeahead cannot hit a database per keystroke: serve from in-memory tries sharded by first 1-2 characters, each node storing top-k completions per prefix precomputed from query-log frequencies with time decay. Suggestion data: distinct prefixes maybe 50M; storing top 10 completions each is too much, so store completions at terminal/popular prefixes and traverse trie nodes with cached top-k at hot prefixes only — memory in the tens of GB across shards, replicated for QPS. Client-side debouncing (100-150 ms), minimum prefix length, and caching per prefix at CDN/edge for head prefixes cut origin load by an order of magnitude; query distribution is Zipfian, so top prefixes dominate.

Full search: inverted index sharded by document ID; each shard returns top-k; merger combines. Index size estimate: 100M docs × 200 terms × ~10 B/posting compressed ≈ 200 GB plus stored fields — a modest fleet. Ranking tiers: BM25 retrieval ~1,000 candidates, GBDT/ML re-rank top 100, cross-encoder top 50 if budget allows. Freshness: near-real-time indexing via segment merges (seconds-minutes) for documents; suggestion index rebuilt/stream-updated every minutes for trending terms, with decay so yesterday's spike fades. Spell correction via edit-distance candidates scored by frequency, applied conservatively.

Query-log mining is the flywheel: logged queries with clicks train spelling, suggestions, and ranking, but logs need privacy handling — aggregation thresholds, retention limits, and removal of rare personal queries before they can surface as suggestions. Federated search (blending results from products, docs, people) adds a blending layer with per-vertical rankers and intent-based allocation of result slots. Autocomplete for structured entities (people, places, tickers) merges entity suggestions with query completions, ranked jointly. Evaluation combines offline judged sets, interleaving experiments for ranking changes, and guardrail metrics for latency and zero-results, because small relevance wins that cost 100 ms usually lose in production.

## Comparisons & trade-offs
| Choice | Wins when | Loses when |
|---|---|---|
| Trie with cached top-k | prefix latency, memory-bounded | updates/freshness complexity |
| Inverted index prefix query | one system for both | per-keystroke cost at scale |
| Edge-cached suggestions | head-prefix QPS offload | personalisation, freshness |
| BM25 only | exact, explainable, cheap | synonyms, intent |
| Hybrid BM25 + embeddings | recall, paraphrase | exact IDs, index cost |
| Precomputed result pages | head-query latency | tail coverage, staleness |

## Scaling and cloud mapping
Stateless query tier behind load balancer; index shards replicated for QPS, suggestion service in-memory with fast reload from snapshots. AWS: OpenSearch, ElastiCache, CloudFront for head caching, Kinesis for query logs. GCP: Agent Search (formerly Vertex AI Search) or self-hosted OpenSearch on GKE, Memorystore, Cloud CDN. Azure: Foundry IQ (Azure AI Search), Azure Managed Redis, Front Door. Multi-region: regional indexes with async document replication; typeahead served regionally from replicated tries.

## Failure modes & traps
Per-keystroke requests without debounce/cache melting the suggestion tier. Offensive or private suggestions mined from raw query logs without filtering and frequency thresholds. Trending-term staleness or, conversely, manipulation via query spam inflating suggestions. Personalised suggestions leaking across users through shared caches — cache keys must exclude personalisation or segment it. Shard fan-out tail latency: p99 of 50 shards is the max, so hedged requests and partial results matter. Zero-result dead ends without spell/semantic fallback.

## Interview follow-ups
**Q: Suggestions update for a breaking event?** A: Streaming query-log aggregation with decay, minute-level trie/top-k refresh, manual blocklist/allowlist overrides.
**Q: Personalised typeahead?** A: Blend global top-k with user history client- or session-side; keep shared caches global-only.
**Q: Typo tolerance in typeahead?** A: Fuzzy prefix matching with edit distance on early characters, scored below exact-prefix matches.
**Q: Shard is slow during search?** A: Deadline with partial results, hedged replica requests, replica health-based routing.
**Q: Measure quality?** A: Suggestion acceptance rate, search success/reformulation rate, zero-result rate, NDCG on judged sets.

## Rubric & closing
Strong answers size keystroke QPS, precompute top-k per prefix, exploit Zipf caching, and separate suggestion freshness from document indexing. Closing: "Typeahead is served from sharded in-memory tries with precomputed top-k completions, edge-cached for head prefixes and refreshed from decayed query logs. Full search fans out to inverted-index shards, ranks in tiers from BM25 to ML re-ranking, and falls back semantically on zero results. Safety filtering and personalisation boundaries are explicit, and tail latency is managed with deadlines and partial results."

## Cheat sheet
- Typeahead QPS ≈ 5× search QPS; debounce, min prefix, edge-cache head prefixes.
- Trie + cached top-k at hot prefixes; rebuild from decayed query logs.
- Search: shard fan-out, BM25 → ML re-rank tiers, partial results on deadline.
- Filter suggestions (policy, privacy thresholds) before serving.
- Zipf skew is the capacity plan: cache the head, compute the tail.

## Primary sources


- AWS Documentation, Choosing an AWS compute service (EC2, Lambda, ECS/EKS, Fargate, Batch): https://docs.aws.amazon.com/decision-guides/latest/decision-guides/choosing-aws-compute-service.html?tag=sekin0c-20
- Google Cloud Documentation, Select a managed container runtime environment (Cloud Run incl. functions, GKE Autopilot): https://cloud.google.com/architecture/select-managed-container-runtime-environment
- Microsoft Learn, Comparing AKS with other Azure container options (AKS Automatic, Container Apps, Functions): https://learn.microsoft.com/en-us/azure/aks/compare-container-options-with-aks
- Google Cloud Documentation, Gemini Enterprise Agent Platform name changes (Vertex AI -> Agent Platform, Agent Engine -> Agent Runtime, Vertex AI Search -> Agent Search, Vector Search 2.0 -> Agent Retrieval): https://cloud.google.com/gemini-enterprise-agent-platform/vertex-ai-name-changes
- Microsoft Learn, What is Foundry IQ? (Azure AI Search is now Foundry IQ; agentic retrieval): https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/what-is-foundry-iq

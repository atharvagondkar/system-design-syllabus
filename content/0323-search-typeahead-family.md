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

## Deep dive — derivations, edge cases and decision rules

Typeahead capacity can be derived from prefix concentration. Let total suggestion traffic be $Q$, and let prefix shard $j$ receive share $p_j$. The hottest shard, not the average, sets replica count:

$$R_j\ge\frac{Qp_j}{u\,q_{node}}$$

where $q_{node}$ is sustainable queries per replica and $u$ is target utilisation. Natural language prefixes are brutally skewed: a few initial letters and trending phrases dominate, while most possible prefixes are cold. Hashing by full prefix spreads load but destroys locality for traversal; sharding by first character preserves locality but creates hot shards. A practical compromise splits only hot prefixes more deeply, replicating their top-$k$ lists widely and treating the structure as a cache with a ranking policy rather than a uniform database.

Use an e-commerce catalogue instead of web search: $12$ million products, $18{,}000$ searches per second at peak, and $72{,}000$ debounced typeahead requests per second. Suppose the hottest two-letter prefix attracts $7\%$ of suggestion traffic, or $5{,}040$ requests per second. If one in-memory replica sustains $6{,}000$ simple top-$k$ lookups per second at $60\%$ target utilisation, usable capacity is $3{,}600$, so that prefix needs at least two replicas before failover headroom; three is the honest number. Edge caching the top $5{,}000$ prefixes with a $60$-second TTL might absorb $55\%$ of requests, cutting origin suggestion load to about $32{,}400$ per second. Sensitivity changes during a product launch: if one brand prefix jumps from $1\%$ to $12\%$ of traffic in ten minutes, static shard weights fail, so autoscaling and cache admission must react to prefix velocity. Personalisation weakens the cache because user-specific lists cannot be shared; blending a small personal list client-side preserves the shared head cache.

Edge cases include misspellings that share prefixes with unsafe terms, autocomplete revealing embargoed product names, and query logs containing order numbers or addresses. A suggestion can be statistically popular because a bot campaign manufactured it. Faceted search adds another trap: the top completion may lead to zero in-stock results in the user's region, making a technically relevant suggestion commercially useless. Ranking by clicks alone creates position bias, where the first suggestion gathers clicks because it was first. Language and transliteration multiply prefix spaces, and right-to-left text breaks naive substring assumptions.

Apply rules based on skew and risk. If a prefix shard exceeds target utilisation while fleet average is low, then split or replicate that prefix instead of adding uniform capacity. If suggestions depend on stock or region, then filter completions against availability before ranking by popularity. If a term's query velocity is anomalous relative to clicks and purchases, then quarantine it from suggestions pending review. If personalisation reduces shared-cache hit ratio materially, then move personal blending to the client or session tier. If zero-result searches rise after a ranking change, then treat suggestion quality as failed even when click-through improves.

Offline evaluation should replay logged prefixes exactly as users typed them, including deletions and pauses, because final queries hide the suggestion path. Measure whether the eventual clicked product appeared in suggestions at each prefix length, how often the first suggestion was wrong, and how latency varied by prefix popularity. In the catalogue example, a brand launch can shift $12\%$ of typeahead traffic to one prefix; replaying last month's logs would miss that concentration, so evaluation needs a trending-query suite refreshed daily. Guardrails include suggestion acceptance, zero-result rate, reformulation rate, and purchases per search session. A change that raises acceptance by pushing generic popular terms may still harm long-tail shoppers whose specific model numbers disappear. Segment metrics by new versus returning users, language, and category. If a model improves head queries while degrading tail recall, capacity and quality decisions should not be averaged into a single score.

### Sources
- [Apache Lucene documentation](https://lucene.apache.org/core/documentation.html)
- [Elasticsearch similarity settings](https://www.elastic.co/guide/en/elasticsearch/reference/current/index-modules-similarity.html)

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

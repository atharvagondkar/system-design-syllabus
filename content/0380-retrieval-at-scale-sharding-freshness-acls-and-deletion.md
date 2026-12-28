---
title: Retrieval at scale: sharding, freshness, ACLs and deletion
group: 17 · Latest AI systems design
order: 380
---
# Retrieval at scale: sharding, freshness, ACLs and deletion

> 17.4 The RAG family: types & when each wins · Priority P0

## Definition

**Retrieval at scale** is the infrastructure discipline behind production RAG: **sharding** the index across nodes, keeping it **fresh** as documents change, enforcing **ACLs** so users retrieve only what they may see, and honouring **deletion** so removed content actually disappears from every index and cache. Demo RAG ignores all four; production systems fail on them — stale answers, permission leaks, and deleted data resurfacing are the incidents that end deployments.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| ingest + ACLs      |     | sharded vector     |     | filtered retrieval |
|                    | --> | index              | --> |                    |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- freshness/deletion ----+
```

## Intuition

A vector index over a static corpus is a library book; a production index is a living system fed by document pipelines, permission changes, and deletion requests, queried by many tenants with different rights. The hard problems are distributed-systems problems wearing AI clothes: partitioning, replication, consistency, access control at query time, and garbage collection across derived artefacts (embeddings, BM25 postings, caches, summaries). Design them explicitly or discover them in an audit.

## How it works

**Sharding:** partition by tenant (isolation, noisy-neighbour control), by document hash (even load), or by domain/collection (routing). Queries fan out to relevant shards and merge top-k — scatter-gather latency is set by the slowest shard, so shard count and replication for hot shards matter. Each shard holds vector + lexical indexes; hybrid retrieval must fuse per shard or globally with consistent scoring.

**Freshness:** ingestion pipeline — source change events (CDC/webhooks) → parse/chunk/embed → index upsert with document version. Freshness SLA (e.g. searchable within 5 minutes of publish) drives pipeline design: streaming upserts versus batch rebuilds, and handling updates as delete-plus-insert with version checks so stale chunks never outrank current ones. Index structures differ: HNSW accepts inserts but deletes tombstone; segment-based indexes (Lucene-style) merge segments in background.

**ACLs:** the critical design choice — filter during retrieval, not after. Post-filtering top-k by permissions destroys recall for restricted users (their top-50 may filter to 3) and risks leakage through counts/snippets. Approaches: ACL metadata on chunks with filter-aware ANN search; per-tenant/per-group indexes where isolation is strict; query-time permission tokens expanded to group memberships. Permission changes must propagate to the index as fast as document changes.

```
query -> auth context (tenant, groups) -> shard routing -> filter-aware hybrid search per shard
      -> merge/fuse -> rerank (ACL already enforced) -> cite
freshness: change event -> chunk/embed -> versioned upsert; SLA = publish-to-searchable time
deletion: tombstone immediately (unsearchable) -> purge vectors/postings/caches/summaries -> audit
```

**Deletion:** tombstone first so content is unsearchable immediately, then purge from vector index, lexical index, caches, generated summaries/graph artefacts, and backups per retention policy — with an audit query proving absence. Legal/privacy deletion (GDPR-style) needs this cascade designed in, not improvised.

**Operability:** index versioning and blue-green rebuilds for embedding-model changes (re-embedding a corpus is a migration), recall monitoring against golden queries, shard health and skew dashboards, cost per query by tenant.

## Worked example

Hypothetical: enterprise search over 20M chunks, 500 tenants, documents updated continuously, permission model with groups. Sharding by tenant groups keeps isolation; large tenants get dedicated shards. Freshness SLA 5 minutes: change events stream through chunk/embed/upsert with version stamps; a document updated twice in a minute indexes only the latest version. ACLs as chunk metadata with filter-aware search: a user in 3 groups retrieves only permitted chunks during ANN traversal, preserving recall versus post-filtering that, in this illustration, dropped effective recall@10 from 90% to 61% for restricted users. Deletion: a departed employee's documents tombstoned in under a minute, purged from indexes and caches within 24 hours, audit-verified. Embedding-model upgrade runs as blue-green: new index built in parallel, golden-query recall compared, traffic switched, old index retired.

## Comparisons & trade-offs

| Concern | Approach | Strength | Weakness |
|---|---|---|---|
| Sharding by tenant | Isolation, per-tenant scaling | Skew: giant tenants need sub-sharding |
| Sharding by hash | Even load | Cross-tenant queries fan out everywhere |
| ACL post-filtering | Simple | Recall collapse, leakage risk |
| Filter-aware ANN | Recall preserved, secure | Index must support filtered traversal |
| Per-tenant indexes | Strongest isolation | Operational sprawl at many tenants |
| Streaming upserts | Minutes-level freshness | Pipeline complexity, version discipline |
| Batch rebuilds | Simple, consistent | Stale between rebuilds |

## Failure modes & traps

- **Post-filter ACLs:** restricted users get near-empty results or, worse, snippets leak through counts and suggestions.
- **Stale chunks outranking current:** updates inserted without versioning/deleting old chunks; answers cite superseded policy.
- **Deletion that misses derived artefacts:** vectors purged but summaries, caches, or graph nodes still surface the content.
- **Permission-change lag:** documents re-permissioned in source, index ACLs updated hours later — a leak window.
- **Scatter-gather tail latency:** slowest shard sets p99; replicate hot shards, cap fan-out, set per-shard deadlines.
- **Embedding migration without blue-green:** mixed-model vectors in one index silently degrade recall.

## Interview follow-ups

**Q: Why must ACLs apply during retrieval, not after?** A: Post-filtering destroys recall for restricted users and risks leakage; filter-aware search enforces permissions inside traversal.

**Q: How do you guarantee freshness?** A: Change-event pipeline with versioned upserts and a publish-to-searchable SLA, monitored end-to-end.

**Q: Deletion design?** A: Immediate tombstone, then purge across vector/lexical indexes, caches, and derived artefacts, with audit verification.

**Q: Shard by tenant or hash?** A: Tenant for isolation and ACL simplicity, sub-sharding large tenants; hash for even load when isolation is handled in-index.

**Q: How do you change embedding models safely?** A: Blue-green index rebuild, golden-query recall comparison, traffic switch, retire old index — never mix model versions.

## Deep dive — derivations, edge cases and decision rules

### Selectivity, overfetch and fan-out tails

Access control changes the effective size of the searchable corpus. If only a fraction $a$ of chunks is visible to a user and retrieval post-filters an unfiltered top-$K$ list, the expected visible count is roughly $aK$ when permissions are uncorrelated with relevance. To obtain $k=10$ visible results at $a=0.02$, one must fetch about $K=k/a=500$ candidates, and variance means some queries still fall short. Filter-aware traversal avoids that overfetch but may need to explore more graph neighbours when visible nodes are sparse. Sharding adds a tail-latency mechanism. If each of $S$ shards independently meets a deadline with probability $0.99$, all shards meet it with probability $0.99^S$. For $S=64$, that is only $52.6\%$, so a per-shard p99 design becomes roughly a coin flip at query level. Freshness obeys queueing arithmetic: by Little's law, $L=\lambda W$, where $\lambda$ is document-change arrival rate and $W$ is publish-to-searchable time. If changes arrive at 300 per second and the pipeline holds 90,000 documents in flight, average freshness lag is $300$ seconds, exactly at a five-minute SLA with no headroom for bursts.

$$
K_{\mathrm{fetch}}\approx\frac{k}{a},\qquad P(\mathrm{all\ shards\ on\ time})=0.99^{S},\qquad L=\lambda W.
$$

### Legal-document platform with narrow permissions

Imagine a hypothetical legal platform holding 80 million chunks across law-firm matters. A typical associate can access $1.5\%$ of chunks, while a partner can access $12\%$. Post-filtering for the associate requires fetching about $10/0.015\approx667$ candidates for ten visible results; for the partner, about $83$. That eightfold difference means one global overfetch setting either starves associates or wastes compute on partners. Filter-aware search with permission bitmaps is therefore not an optimisation but a fairness requirement. Sensitivity to matter structure matters: if relevance concentrates inside accessible matters, effective $a$ among top candidates may be $20\%$, not $1.5\%$, and post-filtering looks deceptively fine in tests using realistic queries. Adversarial or cross-matter research queries break that correlation. Freshness shows similar sensitivity. At 120 changed documents per second and 45,000 in flight, lag averages $375$ seconds. Halving embedding batch delay so in-flight falls to 24,000 cuts lag to $200$ seconds without adding index nodes. Deletion capacity must be sized too: purging 2 million chunks from vector, lexical and summary stores at a safe 5,000 chunks per second takes 400 seconds of pure purge work, excluding cache invalidation and audit scans. A one-hour deletion promise is feasible; a one-minute promise requires tombstoning to carry the guarantee while purge proceeds asynchronously.

### Consistency traps

Permission revocation and document update can race: a chunk may be re-embedded with new text but old ACLs, briefly exposing revised content to a removed group. Version vectors or a single atomic metadata record prevent mixing fields from different generations. Embedding-model migration creates another mixed state if old and new vectors share an index and scores are compared as if commensurable. Deletion audits that query only the primary index miss reranker caches, query-result caches, generated summaries and analytics exports. Hot-shard skew can arise from one large tenant whose documents dominate a hash range, while tenant-based sharding can strand capacity when that tenant is idle. Replica lag means a tombstone may be visible on one replica and not another, so read-your-delete guarantees need routing or version checks after legal removal.

### Design rules with numbers

- If median visible fraction $a$ is below $0.05$, then post-filtering is disallowed for interactive search.
- If shard count exceeds 32, then per-shard deadlines must target at least p99.9 or partial-result policy must be explicit.
- If in-flight documents imply $W$ above $70\%$ of the freshness SLA at peak $\lambda$, then add pipeline capacity before tightening the SLA.
- If a deletion request is legally urgent, then tombstone synchronously and verify absence across derived stores within the stated purge window.
- If ACL and content versions differ on any chunk, then exclude that chunk until reconciliation completes.

### Sources
- [Efficient and Robust Approximate Nearest Neighbor Search Using Hierarchical Navigable Small World Graphs](https://arxiv.org/abs/1603.09320)
- [Regulation (EU) 2016/679, General Data Protection Regulation](https://eur-lex.europa.eu/eli/reg/2016/679/oj)

## Cheat sheet

- Shard for isolation/load; scatter-gather tail latency managed by replication and deadlines.
- Freshness: change events, versioned upserts, publish-to-searchable SLA.
- ACLs filter-aware during retrieval; permission changes propagate like document changes.
- Deletion: tombstone now, purge everywhere, audit absence.
- Blue-green rebuilds for embedding-model migrations.
- Monitor recall on golden queries, shard skew, cost per tenant.

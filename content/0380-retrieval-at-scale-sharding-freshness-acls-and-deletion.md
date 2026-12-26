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

## Cheat sheet

- Shard for isolation/load; scatter-gather tail latency managed by replication and deadlines.
- Freshness: change events, versioned upserts, publish-to-searchable SLA.
- ACLs filter-aware during retrieval; permission changes propagate like document changes.
- Deletion: tombstone now, purge everywhere, audit absence.
- Blue-green rebuilds for embedding-model migrations.
- Monitor recall on golden queries, shard skew, cost per tenant.

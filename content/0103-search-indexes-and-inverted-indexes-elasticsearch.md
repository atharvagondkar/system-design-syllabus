---
title: Search indexes and inverted indexes (Elasticsearch)
group: 5 · Databases
order: 103
---
# Search indexes and inverted indexes (Elasticsearch)

> 5.3 Database types & specialised stores · Priority P0
## Definition

A search index is a data structure optimised for finding documents matching terms and filters, ranked by relevance. Its core is the inverted index: a dictionary mapping each term to a postings list of documents containing it (with positions, frequencies, and field information). Elasticsearch/OpenSearch and Lucene implement this with sharding, replication, near-real-time refresh, and BM25 relevance scoring. Search indexes are derived data — built from a primary store via indexing pipelines — and trade strong consistency and transactional guarantees for text search, faceting, and ranking that relational indexes cannot provide.

## Intuition

A book's index at the back maps words to pages; searching the book cover-to-cover for every query would be absurd. The inverted index is that back-of-book index for your whole corpus: to find documents containing "wireless headphones", you look up both terms' page lists and intersect them, rather than scanning every document. Ranking then asks which of the matching documents is most about those terms — rare terms count more than common ones, repeated mentions count with diminishing returns, and short documents mentioning a term are more focused than long ones. That intuition, formalised, is BM25.

## Diagram

```text
Docs --> Analyser (tokenise, stem) --> Inverted index
         term -> postings [doc ids, freq, positions]
Query --> dictionary lookup --> merge postings --> BM25 rank + filters
Elasticsearch: shards/replicas, ~1s refresh (near-real-time visibility)
```

## How it works

**Analysis pipeline.** Text is analysed at index and query time identically: tokenisation (splitting), lowercasing, stop-word removal, stemming/lemmatisation ("running" → "run"), synonyms, and language-specific analysers. Mismatched analysis between indexing and querying is a classic cause of "search cannot find what is plainly there". Keyword fields (exact values for filtering/faceting) bypass analysis; text fields are analysed. Choosing per field is schema design.

**Inverted index internals.** Term dictionary (often a finite-state transducer in Lucene) points to postings lists, compressed with delta encoding and bit-packing, storing doc IDs, term frequencies, and positions for phrase queries. Indexes are built from immutable segments: new documents go to a buffer, refresh (default `refresh_interval` 1s in Elastic Stack — [Elastic near-real-time search docs](https://www.elastic.co/docs/manage-data/data-store/near-real-time-search)) makes them searchable as a new segment, background merges combine segments and purge deleted documents. Near-real-time means a just-indexed document may be invisible for about a second — design UX and tests around it.

**BM25 scoring.** For term t in document d:

```
score += IDF(t) * ( tf * (k1 + 1) ) / ( tf + k1 * (1 - b + b * |d|/avgdl) )
IDF(t) = log(1 + (N - df + 0.5) / (df + 0.5))
k1 ≈ 1.2 (term-frequency saturation), b ≈ 0.75 (length normalisation)
```

Rare terms (low document frequency df) score higher; term frequency saturates; long documents are penalised. Production ranking layers business signals on top: recency, popularity, personalisation, boosting fields (title over body), and increasingly vector/semantic retrieval fused with lexical scores.

**Cluster layout.** An index is split into primary shards (each a Lucene index), with replica shards for availability and read scaling. Shard count is fixed at creation for primary shards (reindex to change, or use split/shrink APIs); too many small shards waste heap and slow queries (each query fans out to all shards), too few limit parallelism and node balance. Rule-of-thumb shard sizes are tens of GB. Routing by a key (tenant, user) can confine queries to one shard in multi-tenant setups.

**Indexing pipeline.** Primary store remains source of truth; changes flow via CDC/outbox to an indexer that transforms and bulk-indexes documents, handling updates as delete+reindex of the document. Reindexing into a new index with alias swap is the standard path for mapping changes. Idempotent document IDs make replays safe.

## Worked example (hypothetical)

Hypothetical: an e-commerce catalogue, 20 million products, search at 3,000 queries/sec with filters (category, price range, brand facets) and relevance ranking. Index design: title/description as analysed text with synonyms ("sneakers" ≈ "trainers"), brand/category as keyword fields for filters/facets, price as numeric for range queries, popularity as a ranking signal. Sizing: assume ~2 KB indexed size per product after compression → 40 GB primary data; 4 primary shards of 10 GB with 1 replica each across 4+ nodes spreads query load; each query fans out to 4 shards and merges top results. Freshness: price/stock updates stream via CDC with ~1–5s visibility lag, acceptable for search; the product page itself reads price/stock from the primary store. Facet counts come from aggregations over the filtered set, cached for popular queries. The design states derived-data lag, shard fan-out, and where truth lives — the three things interviewers probe.

## Comparisons & trade-offs

| Approach | Text relevance | Filters/facets | Freshness | Notes |
|---|---|---|---|---|
| Elasticsearch/OpenSearch | BM25 + signals, analysers | Aggregations, keyword fields | ~1s NRT refresh | Derived index, cluster ops |
| Postgres FTS (tsvector) | Basic ranking | SQL filters | Transactional | Fine at modest scale |
| SQL LIKE %term% | None | Exact filters | Strong | Full scans, no ranking |
| Vector search | Semantic similarity | Metadata filters | Index-dependent | Complements lexical |
| Dedicated SaaS search | Tuned relevance, typo tolerance | Built-in | API-fed | Cost, data leaves your infra |

## Failure modes & traps

- **Treating the search index as source of truth:** it is derived, eventually consistent, and rebuildable; losing the pipeline means losing search.
- **Analyser mismatch** between index and query time, or keyword vs text field confusion breaking filters.
- **Over-sharding:** hundreds of tiny shards, heap pressure, slow fan-out on every query.
- **Deep pagination** (`from + size` beyond 10k) exploding memory; use search_after cursors.
- **Mapping explosion** from dynamic fields (user-generated keys) destabilising the cluster.
- **Relevance without evaluation:** tuning boosts by vibes; maintain judged query sets and measure NDCG or click metrics.

## Interview follow-ups

**Q: How does an inverted index answer a query?** A: Analyse query terms, fetch postings lists, intersect/union per query logic, score matches with BM25 plus signals, return top-k per shard and merge.

**Q: Why is search near-real-time, not immediate?** A: Documents become searchable at refresh when a new segment is published (default ~1s); shorter refresh costs indexing throughput.

**Q: How do you keep the index in sync?** A: CDC/outbox from the primary store into an idempotent indexer; alias-swap reindexing for mapping changes; the primary store stays authoritative.

**Q: Shard sizing guidance?** A: Tens of GB per shard, enough shards for parallelism and node balance, few enough that per-query fan-out stays cheap; primary count is hard to change later.

**Q: Lexical vs vector search?** A: BM25 excels at exact terms, names, SKUs; vectors excel at semantic paraphrase; hybrid retrieval with rank fusion is the modern default for user-facing search.

## Cheat sheet

- Inverted index: term → postings; analysis identical at index/query time.
- BM25: rare terms weigh more, TF saturates, length normalised.
- Derived data with ~1s NRT lag; primary store remains truth; CDC-fed.
- Shards tens of GB; fan-out cost and deep pagination are the traps.

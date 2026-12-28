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

## Deep dive — derivations, edge cases and decision rules

### Mechanism: postings intersection and where BM25 saturates

For a conjunctive query over terms with document frequencies $df_1 \le df_2 \le \dots$, galloping intersection costs roughly $O(df_1 \log(df_2/df_1))$ rather than $O(df_1+df_2)$, because the rarest term's postings list drives the search and skip pointers jump through longer lists. This is why adding one rare term (a SKU, a surname) collapses query cost, while queries of only common terms ("the best phone") are the expensive ones and lean on block-max WAND pruning: each block of postings stores its maximum possible score contribution, letting the engine skip blocks that cannot beat the current top-$k$ threshold. BM25's term-frequency factor $tf(k_1+1)/(tf+k_1(\cdot))$ saturates: with $k_1=1.2$, going from $tf=1$ to $tf=2$ raises the factor far more than $tf=10$ to $tf=20$, which is precisely the anti-keyword-stuffing property. The inverse document frequency term $\ln(1+(N-df+0.5)/(df+0.5))$ falls to near zero as $df\to N$, so ubiquitous terms contribute almost nothing regardless of frequency.

$$
\text{cost}_{\cap}\approx O\!\left(df_{\min}\log\frac{df_{\text{other}}}{df_{\min}}\right),\qquad \lim_{tf\to\infty}\frac{tf(k_1+1)}{tf+k_1}=k_1+1
$$

### Second worked example (hypothetical): support-ticket search sensitivity

Hypothetical: 60 million support tickets, average 120 analysed tokens each, searched by agents at 400 queries/sec with filters on account and status. Postings volume is $60\text{M}\times 120 = 7.2$ billion postings; at roughly 1–2 bytes per posting after delta/bit-packing plus positions, expect 15–30 GB of index before replicas. A query "refund invoice 8841" is cheap because the numeric token's $df$ may be a few hundred. Sensitivity runs the other way for filter selectivity: filtering to one enterprise account holding 0.5% of tickets still requires intersecting postings cluster-wide unless routing by account confines the query to one shard — routing cuts fan-out from, say, 12 shards to 1 and scanned postings by about $200\times$, at the price of shard imbalance when one account holds 20% of tickets. Refresh tuning is the other lever: dropping `refresh_interval` from 1s to 30s for this internal tool reduces segment creation thirtyfold and merges get cheaper, while agents tolerate half a minute of indexing lag; the same change on a customer-facing catalogue would surface as "my new listing is missing" complaints. Shard count follows data, not query rate: at 25 GB primary, two to three primary shards suffice, and twelve would mostly buy fan-out overhead.

### Edge cases and failure analysis

Deletes and updates are tombstones inside segments until merges purge them, so an index with 50% churn carries up to twice the live postings and every query pays for dead documents. Aggregations over high-cardinality keyword fields can exhaust heap via circuit breakers, especially nested bucket aggregations whose bucket count multiplies across levels. Analyser asymmetry — synonyms applied at index time only, or stemming at query time only — produces zero-result queries for documents that plainly exist, and is undetectable from cluster health. Deep pagination with `from+size` forces every shard to materialise and ship that many hits; page 1,000 at size 20 means 20,000 candidates per shard merged at the coordinator. Finally, relevance is corpus-relative: as $N$ and $df$ drift with growth, scores shift, so A/B comparisons across index rebuilds need judged query sets, not raw score thresholds.

### Decision rules and thresholds

Target shard sizes of roughly 10–50 GB and keep total shards per node in the low hundreds at most; if average shard size is under 1 GB, you are over-sharded. Use routing when a filter key (tenant/account) appears in nearly every query and its cardinality is high enough to balance shards; avoid it when the largest tenant exceeds about 10% of data. Cap `from+size` near 10,000 and switch to `search_after` beyond that. Set refresh to 1s only where visibility truly matters; bulk loads should use 30s or `-1` with a final refresh. If judged-set NDCG does not move, boost tuning is noise — change analysis, fields, or retrieval model instead.

### Sources

- [Elasticsearch reference](https://www.elastic.co/guide/en/elasticsearch/reference/current/index.html)
- [Apache Lucene](https://lucene.apache.org/core/)

## Cheat sheet

- Inverted index: term → postings; analysis identical at index/query time.
- BM25: rare terms weigh more, TF saturates, length normalised.
- Derived data with ~1s NRT lag; primary store remains truth; CDC-fed.
- Shards tens of GB; fan-out cost and deep pagination are the traps.

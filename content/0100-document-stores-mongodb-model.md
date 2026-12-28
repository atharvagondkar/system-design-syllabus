---
title: Document stores (MongoDB model)
group: 5 · Databases
order: 100
---
# Document stores (MongoDB model)

> 5.3 Database types & specialised stores · Priority P1
## Definition

A document store persists self-describing, semi-structured documents — typically JSON/BSON objects with nested fields and arrays — as the unit of storage and retrieval, indexed by fields within documents. MongoDB is the archetype: collections of documents, each up to 16 MB, with secondary indexes, an aggregation pipeline for analytics-style queries, replica sets for high availability, and sharding for horizontal scale. The model suits data that is naturally aggregate-shaped: an entity and its closely-owned sub-entities fetched and updated together, with shape varying somewhat between records.

## Intuition

Relational modelling shreds an order into rows across orders, items, addresses, and payments tables, then reassembles it with joins on every read. A document store keeps the order as one nested object, the way the application already thinks about it: fetch one document, get the whole aggregate, no joins. The trade is the mirror image: questions that cut across aggregates — all items sold last week grouped by product — were natural joins and become aggregation pipelines or application work. Document modelling is therefore aggregate design: deciding what lives together in one document, knowing that whatever you embed is cheap to read together and awkward to query separately.

## Diagram

```text
Document: { _id, name, attrs: {...}, tags: [...] }  (nested, varied)
  Index fields inside documents; shard by key for scale
  Embed: read together, bounded growth. Reference: shared/unbounded.
MongoDB model: flexible schema, aggregation pipeline, multi-doc txns exist
```

## How it works

**Embed vs reference.** The central modelling decision. Embed sub-entities when they are owned by the parent, bounded in count, and read together (order items inside an order, addresses inside a user). Reference by ID when the sub-entity is shared, unbounded, or queried independently (products referenced by orders; comments on a viral post, which would blow past document size and create a hot document). Unbounded arrays inside documents are the classic anti-pattern: document growth causes rewrites/moves, updates contend on one document, and the 16 MB limit arrives as a production incident.

```
{ _id: ObjectId("..."), customer_id: 42, status: "paid",
  items: [ {sku: "A1", qty: 2, price: 499}, {sku: "B7", qty: 1, price: 1299} ],
  shipping: { city: "Pune", pin: "411001" },
  total: 2297, created_at: ISODate("2026-12-26T09:00:00Z") }
```

**Indexes and queries.** B-tree indexes on fields, including nested/array fields (multikey indexes index each array element), compound indexes with the same leftmost-prefix logic as relational, plus text and geospatial indexes. Queries filter on document fields; `$lookup` performs a left-outer join to another collection but is comparatively expensive and unsharded-friendly — a signal the model may want embedding or a read model instead. Aggregation pipeline stages (`$match`, `$group`, `$sort`, `$project`) compose analytics queries; `$match` early with index support decides whether the pipeline is fast or a collection scan.

**Consistency and transactions.** Single-document updates are atomic — a major reason to embed an aggregate. Replica sets provide failover with majority-committed writes (`w: "majority"`) and read preferences trading freshness for locality. Multi-document ACID transactions exist in modern MongoDB but carry performance and operational costs; needing them pervasively suggests the aggregate boundaries or the store choice deserve re-examination.

**Sharding.** Shard key choice mirrors general sharding: hashed keys spread load, ranged keys preserve range locality, and a poorly chosen key creates hot shards (monotonic `_id` with range sharding sends all inserts to one shard). Queries including the shard key route to one shard; others scatter-gather. Schema flexibility is per-document, so validation rules (JSON Schema validators) and application contracts replace DDL discipline — flexibility without validation becomes data archaeology.

## Worked example (hypothetical)

Hypothetical: a product catalogue, 5 million products, attributes varying wildly by category — laptops have RAM/CPU, shoes have size charts, books have ISBN/authors. Relational modelling needs either sparse columns, EAV tables (entity-attribute-value, painful to query), or per-category tables. Document model: one product document per item with category-specific attribute subdocuments, indexes on `(category, price)` and multikey on tags, text index on title. Read path fetches whole product in one lookup. Inventory counts, however, update constantly and are queried across products, so they live in a separate collection (or Redis) referenced by SKU — embedding them would make every stock change rewrite a large product document and contend with catalogue reads. Reviews are referenced, not embedded, because a popular product accumulates unbounded reviews; the product document stores only `review_count` and `avg_rating` aggregates maintained asynchronously.

## Comparisons & trade-offs

| Dimension | Document (MongoDB) | Relational | Wide-column |
|---|---|---|---|
| Unit | Nested document/aggregate | Row, joined at read | Partition of rows |
| Schema | Flexible per document | Enforced, migrations | Flexible columns, key-designed |
| Joins | `$lookup`, costly | Native, optimised | None by design |
| Atomicity | Single document (+ multi-doc txns) | Full ACID | Single partition |
| Scaling | Sharding by key | Vertical, then sharding | Horizontal by partition |
| Best fit | Aggregate-shaped, variable schema | Relationships, invariants | Massive known-pattern access |

## Failure modes & traps

- **Unbounded embedded arrays** (comments, events, history) growing documents into rewrites, contention, and the 16 MB ceiling.
- **Relational modelling in documents:** normalised collections joined via `$lookup` everywhere — worst of both worlds.
- **Hot shard from monotonic shard key** or low-cardinality key like status.
- **No schema validation:** five spellings of a field name across documents, discovered by analytics.
- **Large documents for small updates:** rewriting megabytes to flip a status flag; split hot fields out.
- **Multi-document transactions as default** instead of fixing aggregate boundaries.

## Interview follow-ups

**Q: Embed or reference?** A: Embed owned, bounded, read-together sub-entities; reference shared, unbounded, or independently queried ones. Unbounded arrays are the red flag.

**Q: When is a document store the wrong choice?** A: Heavy cross-entity joins, strict multi-row invariants, or ad-hoc relational reporting as the primary workload.

**Q: How does atomicity work?** A: Single-document updates are atomic; multi-document transactions exist but cost more — design aggregates so common updates stay within one document.

**Q: Shard key pitfalls in MongoDB?** A: Monotonic keys hotspot inserts under range sharding; low-cardinality keys unbalance shards; queries without the shard key scatter-gather.

**Q: Schema flexibility — how governed?** A: Validators, application contracts, and versioned document shapes with migration-on-read or background backfills.

## Deep dive — derivations, edge cases and decision rules

Document modelling is an optimisation over access patterns, and its costs are quantifiable. Embedding a sub-entity of size $s$ occurring $m$ times per parent makes the parent document size $D = D_0 + ms$; every update to any embedded element potentially rewrites or relocates a document of size $D$ in the storage engine, so write amplification for small updates grows with $m$, while reads of the whole aggregate cost one index lookup plus fetching $D$ bytes instead of $m+1$ lookups and a join. The crossover is governed by read/write ratio and co-access probability: embedding wins when sub-entities are read with the parent in, say, over 80% of accesses and updated rarely; referencing wins when sub-entities are updated independently at rate comparable to parent reads, because each such update then pays $O(D)$ instead of $O(s)$. Index cost has a similar derivation: a multikey index on an array field creates one index entry per array element, so a document with a 1,000-element tag array costs 1,000 index entries, and index size scales with total elements across the collection, not document count — an unbounded array therefore inflates both document size and every multikey index on it. Aggregation follows SQL selectivity: an indexed `$match` before `$group` avoids an $O(N)$ collection scan. Shard-key cardinality bounds balance exactly as in general sharding: with $k$ distinct shard-key values, at most $k$ chunks can exist meaningfully, so a key with 10 distinct values can never balance across 32 shards.

$$D = D_0 + m s, \qquad \text{multikey entries} = \sum_{\text{docs}} |\text{array}|, \qquad \text{embed if } P(\text{co-read}) \text{ high and } m \text{ bounded}$$

**Second worked example (hypothetical).** Take a fitness app's workout log, distinct from the product catalogue above: 3 million users, each workout document embedding its sets — a session has about 24 sets of roughly 120 bytes each, so documents are near 3–4 KB, bounded, always read whole to render the session screen, and written once when the workout completes. Embedding is clearly right: one lookup renders history, and single-document atomicity means a session never appears half-saved. Now contrast the social feed attached to the same app: a popular athlete's post accumulates comments at 2,000/hour during an event. Embedding comments would grow that document by about 240 KB/hour, hit contention on every comment insert, and approach the 16 MB limit within days; comments must be a separate collection indexed by `(post_id, created_at)`, with the post document storing only `comment_count`. The decision flips on the tail (p99.9 comments per post), not the mean: bounded personal-record summaries embed fine, unbounded attempt history does not.

**Edge cases and failure analysis.** Document growth causes relocation in some storage engines and always causes cache churn: a 2 MB document read to flip one boolean evicts roughly 500 small documents' worth of cache. Schema flexibility without validators produces field-name drift (`createdAt` vs `created_at` vs `ts`) that queries silently miss, returning incomplete results rather than errors — the most dangerous failure shape. `$lookup` joins are unindexed on the foreign side in older patterns and scatter across shards, so a design that needs `$lookup` in the hot path has usually chosen the wrong aggregate boundary. Multi-document transactions carry retry and performance costs and interact badly with sharding; pervasive use signals the model, not the database, is wrong.

**Decision rules.** Embed when the sub-entity count is bounded (p99 under roughly 100 elements and total document comfortably under about 1 MB, well below the 16 MB hard limit), co-read probability is high, and updates are parent-driven. Reference when growth is unbounded, the sub-entity is shared across parents, queried independently, or updated at high frequency relative to parent reads. Keep hot, frequently-updated scalar fields (counters, status) in small documents or separate collections when the parent document exceeds roughly 100 KB. Add JSON Schema validators for required fields and types from day one, and version documents with a schema-version field to allow migration-on-read. Verify with explain plans that pipelines start with an indexed `$match`. Choose shard keys with cardinality at least about 100x the shard count, present in dominant queries, and non-monotonic under range sharding; treat any design needing routine multi-document transactions or hot-path `$lookup` as a prompt to redraw aggregates or reconsider a relational store.

### Sources

- [MongoDB Manual: Documents](https://www.mongodb.com/docs/manual/core/document/)
- [MongoDB Manual: Indexes](https://www.mongodb.com/docs/manual/indexes/)

## Cheat sheet

- Document = aggregate; embed bounded owned data, reference the rest.
- Single-document atomicity is the prize; `$lookup` everywhere means wrong model.
- Indexes mirror B-tree rules, including multikey for arrays.
- Watch document growth, 16 MB limit, and shard-key hot spots.

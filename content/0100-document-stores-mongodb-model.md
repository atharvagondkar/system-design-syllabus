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

## Cheat sheet

- Document = aggregate; embed bounded owned data, reference the rest.
- Single-document atomicity is the prize; `$lookup` everywhere means wrong model.
- Indexes mirror B-tree rules, including multikey for arrays.
- Watch document growth, 16 MB limit, and shard-key hot spots.

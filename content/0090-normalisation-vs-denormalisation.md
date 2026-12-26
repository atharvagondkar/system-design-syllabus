---
title: Normalisation vs denormalisation
group: 5 · Databases
order: 90
---
# Normalisation vs denormalisation

> 5.1 Relational internals · Priority P0
## Definition

Normalisation is organising relational data to eliminate redundancy and update anomalies, by decomposing tables so each fact is stored once, in the table whose key it depends on. The normal forms progress from 1NF (atomic values, no repeating groups) through 2NF (no partial dependency on part of a composite key) and 3NF (no transitive dependency on non-key attributes) to BCNF (every determinant is a candidate key). Denormalisation is the deliberate reverse: duplicating data — copying columns across tables, precomputing aggregates, flattening hierarchies — to make specific read paths faster, accepting that writes must maintain the copies and they can drift.

## Intuition

A normalised schema is a single source of truth with references: the customer's address lives in one row, and a thousand orders point at it, so an address change updates one place and every order sees it. The price is read-time assembly — showing an order with customer name and product titles means joining three tables. Denormalisation pre-assembles: copy the customer name onto the order row, and the read is one lookup, but now a name change must update a thousand copies or accept that old orders show the old name. Sometimes that staleness is not a bug but a requirement: an invoice should show the name and price as they were at purchase time, which is denormalisation as historical record.

## Diagram

```text
Normalised:   users | orders | items  (FKs, joins, single truth)
Denormalised: order row copies user_name, item titles (fast read)
Write cost + update anomalies vs read cost; duplicate deliberately,
with a named owner for keeping copies in sync (or accept staleness).
```

## How it works

**Anomalies normalisation prevents.** Update anomaly: a fact stored in many rows gets updated in some but not others. Insert anomaly: you cannot record a fact until an unrelated fact exists (cannot add a product until someone orders it, if product data lives only in order rows). Delete anomaly: deleting the last row carrying a fact destroys the fact (deleting the final order erases the customer's address). If you can name which anomaly a schema suffers, you understand why the decomposition exists.

**The forms, practically.** Most OLTP schemas target 3NF/BCNF: every non-key attribute depends on the key, the whole key, and nothing but the key. Beyond that (4NF, 5NF, multi-valued and join dependencies) matters rarely in interviews. The practical test: if changing one fact requires updating multiple rows, or a column's value is determined by another non-key column, decompose.

```
-- unnormalised: customer_name repeated, product price repeated
orders(order_id, customer_id, customer_name, product_id, product_name, price, qty)

-- 3NF:
customers(customer_id PK, name, ...)
products(product_id PK, name, current_price)
orders(order_id PK, customer_id FK, ...)
order_items(order_id FK, product_id FK, qty, price_at_purchase)
-- price_at_purchase is intentionally denormalised: history, not redundancy
```

**When denormalisation earns its keep.** Read-heavy paths where joins dominate latency or cost; aggregates that are expensive to compute per read (post like-counts, account balances as cached sums); data that must be snapshotted historically; and NoSQL/read-model designs where joins do not exist, so the read shape is materialised at write time (CQRS projections, search indexes, feed tables). Techniques: duplicated columns, summary/counter tables maintained transactionally or asynchronously, materialised views, and JSONB blobs for genuinely variable attributes.

**Keeping copies honest.** Decide the consistency mechanism per copy: same-transaction maintenance (strong, write cost), trigger, CDC-fed projection (eventual, lag to monitor), or periodic reconciliation job that detects and repairs drift. Unowned denormalisation — copies nobody maintains — is how systems end up with three different answers to "what is this customer's name".

**Storage vs compute framing.** Normalisation spends compute at read time (joins) to save storage and write complexity; denormalisation spends storage and write complexity to save read compute. Modern storage is cheap and joins on indexed keys are fast, so the burden of proof is on denormalising: measure the join cost at realistic scale first.

## Worked example (hypothetical)

Hypothetical: a social app shows a post with author name/avatar and like count, read 20,000 times/sec, written rarely. Fully normalised: posts join users for name/avatar, and like count is `COUNT(*)` over a likes table — an indexed count over a viral post's 2 million likes, per read, is untenable. Denormalised design: `posts.like_count` maintained by atomic increment in the same transaction as the like insert (or asynchronously via a counter service with reconciliation), and author name/avatar either joined (one indexed lookup, cheap) or copied onto the post and updated on profile change via CDC. Reads become single-row fetches. The accepted costs: like_count can drift if a code path forgets to maintain it — so a nightly reconciliation recounts and repairs — and profile renames propagate with seconds of lag. Note the asymmetry: 20,000 reads/sec versus a few writes/sec is exactly the ratio that justifies paying write-side complexity.

## Comparisons & trade-offs

| Dimension | Normalised (3NF) | Denormalised |
|---|---|---|
| Fact storage | Once, referenced | Copied per read shape |
| Read cost | Joins/aggregation at read | Single-row/index fetch |
| Write cost | One row | Maintain all copies |
| Consistency | Structural, hard to drift | Needs mechanism + reconciliation |
| Storage | Minimal | Duplication, sometimes large |
| Schema change | Localised | Every copy's writer/reader |
| Best fit | OLTP system of record | Hot read paths, read models, snapshots |

## Failure modes & traps

- **Denormalising before measuring:** joins on indexed keys handle far more than intuition suggests; premature copies create permanent maintenance debt.
- **Copies without an owner/mechanism:** drift discovered by users, not monitoring.
- **Confusing snapshot with redundancy:** price-at-purchase must not update when product price changes; "fixing" it to a join rewrites history.
- **Counter columns under contention:** a single hot counter row serialises writers; shard counters or aggregate asynchronously at scale.
- **Over-normalising:** splitting genuinely inseparable attributes across tables, paying joins for no anomaly protection.
- **JSONB as schema avoidance:** flexible blobs that every query must parse and cannot be constrained or indexed well.

## Interview follow-ups

**Q: What anomalies does normalisation prevent?** A: Update, insert, and delete anomalies arising from storing one fact in many rows or coupling unrelated facts in one table.

**Q: When do you denormalise?** A: Measured hot read paths, expensive aggregates, historical snapshots, and join-free read models — with an explicit maintenance and reconciliation mechanism.

**Q: Is storing price on the order item denormalisation?** A: It is a historical snapshot, semantically a different fact from the product's current price, so it belongs on the order item by design.

**Q: How do you keep denormalised copies consistent?** A: Same-transaction updates for strong needs, CDC projections for eventual, plus periodic reconciliation to detect and repair drift.

**Q: 3NF in one sentence?** A: Every non-key attribute depends on the key, the whole key, and nothing but the key — no partial or transitive dependencies.

## Cheat sheet

- Normalise the system of record to ~3NF; each fact once, anomalies designed out.
- Denormalise measured hot reads/aggregates/snapshots; name the sync mechanism.
- Read:write ratio justifies the trade; counters need contention thought.
- Reconciliation jobs turn drift from silent corruption into a metric.

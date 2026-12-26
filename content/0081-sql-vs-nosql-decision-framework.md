---
title: SQL vs NoSQL decision framework
group: 5 · Databases
order: 81
---
# SQL vs NoSQL decision framework

> 5.1 Relational internals · Priority P0
## Definition

The SQL vs NoSQL decision is choosing a data model and consistency/scaling profile that matches your access patterns, not picking a fashionable product. Relational databases (Postgres, MySQL) store normalised tables, enforce schema and constraints, and answer ad-hoc queries with joins and ACID transactions on a single node (or a carefully sharded cluster). NoSQL is an umbrella for key–value, document, wide-column, and graph stores that typically trade joins and multi-row transactions for horizontal write scaling, flexible schema, and predictable single-key or single-partition access. The framework: start from queries and invariants, then let scale shape and consistency needs eliminate options.

## Intuition

Ask what questions the data must answer. If the questions are known in advance and always fetch by one key or one partition — get user by ID, get messages by conversation, get orders by customer — a NoSQL store shaped exactly around those questions is fast and scales by adding nodes. If the questions are open-ended — finance wants revenue by region by product category by month, with filters nobody predicted — you need a query engine that can compose joins and aggregations at read time, which is what relational databases (and warehouses) are for. Schema rigidity cuts the same way: enforced schema is a liability when the shape genuinely varies per record, and an asset when ten services must agree on what an order is.

## Diagram

```text
Access pattern + consistency + scale shape
   |                    |                     |
   v                    v                     v
Relational (SQL)   Document/wide-column   Key-value/search/vector
joins, txns,       partition-key access,  single-key, inverted
constraints        high write scale       index, ANN
Hybrid is normal: Postgres record + Redis cache + search index.
```

## How it works

**Decision axes, in the order that usually decides:**

1. **Access patterns.** List the top queries with their keys, selectivity, and latency budget. Single-key/partition lookups favour key–value/wide-column/document; multi-entity joins, ad-hoc filters, and aggregations favour SQL.
2. **Invariants and transactions.** Must two rows change atomically (debit + credit, seat + payment)? Single-node SQL gives ACID cheaply. Most NoSQL stores give atomicity within one item/partition/document; cross-partition atomicity needs sagas or compensation.
3. **Scale shape.** Estimate data volume, write rate, and growth. A well-indexed Postgres on suitable hardware can reach tens of thousands of simple transactions/sec and terabyte scale (workload-dependent — benchmark, do not assume); beyond sustained write rates or data sizes that force sharding, wide-column/key–value stores scale writes linearly by partition — at the cost of query flexibility.
4. **Consistency needs.** Strong consistency on one node is SQL's home turf. Geo-distributed multi-writer with tunable consistency points to Cassandra/Dynamo-style systems, accepting eventual consistency and conflict resolution.
5. **Schema evolution.** Heterogeneous, rapidly changing record shapes suit documents; stable, shared, integrity-critical shapes suit enforced relational schema with migrations.
6. **Operability and team skill.** Managed services, backup/restore, observability, and whether the team can actually run the thing at 3 a.m. routinely outweigh theoretical fit.

```
rough capacity sanity check (hypothetical):
  writes/day = 50M  -> ~580/sec avg, ~3,000/sec peak
  -> single Postgres primary is fine; NoSQL scale argument is moot
  writes/day = 5B   -> ~58,000/sec avg, hot partitions likely
  -> sharding or wide-column design becomes a real discussion
```

**The hybrid reality.** Mature systems commonly use both: Postgres as system of record for orders and billing, Redis for cache/sessions, Elasticsearch for search, Cassandra/DynamoDB for high-volume event/message data, and a warehouse for analytics. Polyglot persistence is normal; the interview skill is assigning each dataset to the store whose strengths match its access pattern, and naming the synchronisation cost (CDC, dual writes, outbox) between them.

**Scaling SQL honestly.** Before declaring SQL cannot scale: indexes, connection pooling, read replicas, partitioning, archiving cold data, and vertical scaling carry most products very far. Sharding Postgres (or Vitess/CockroachDB/Spanner) exists but reintroduces cross-shard query and transaction pain — the same pain NoSQL accepted from day one.

## Worked example (hypothetical)

Hypothetical: a food-delivery platform. Orders, payments, and restaurant menus have rich relationships and money invariants; order volume is 2 million/day (~23/sec average). That is comfortably relational: Postgres with ACID transactions for order+payment, joins for support tooling, constraints preventing negative totals. Driver location pings are different: 50,000 drivers pinging every 5 seconds = 10,000 writes/sec of append-only, query-by-driver-and-time data with a 7-day retention. That fits a wide-column or time-series store partitioned by driver ID, where nobody needs joins and eventual consistency is fine. Search over restaurants goes to Elasticsearch, fed by CDC from Postgres. One product, three stores, each justified by its access pattern — that is the reasoning interviewers want, with the sync mechanism named.

## Comparisons & trade-offs

| Dimension | SQL (Postgres/MySQL) | NoSQL (by family) |
|---|---|---|
| Query model | Joins, ad-hoc SQL, aggregations | Pre-designed key/partition access |
| Transactions | ACID, multi-row | Usually single item/partition |
| Schema | Enforced, migrations | Flexible per record |
| Write scaling | Vertical, then painful sharding | Horizontal by partition |
| Consistency | Strong on primary | Tunable, often eventual |
| Best fit | Invariants, reporting, relationships | Huge write volume, known queries |

## Failure modes & traps

- **Choosing NoSQL for "scale" you do not have**, then reimplementing joins and transactions badly in application code.
- **Choosing SQL then sharding by hand** without realising cross-shard queries and foreign keys disappear — you have built a worse NoSQL store.
- **Modelling NoSQL like SQL:** normalised tables in DynamoDB/Cassandra produce scatter-gather reads and hot partitions; design tables per query.
- **Ignoring the sync cost** in polyglot designs: dual writes without an outbox/CDC drift silently.
- **Schema-flexibility as an excuse** for no validation anywhere; flexible storage still needs application-level contracts.
- **Benchmark theatre:** comparing stores on operations your workload never performs.

## Interview follow-ups

**Q: When does Postgres stop being enough?** A: When sustained write throughput or data volume exceeds a large single primary despite indexing/partitioning, or when multi-region active-active writes are required — then discuss sharding or a partitioned store with eyes open about lost joins.

**Q: How do you decide in the first five minutes?** A: Enumerate access patterns and invariants, estimate write/read rates and data size, then check whether single-node ACID plus replicas covers it; only reach for NoSQL when a specific axis demands it.

**Q: Can NoSQL do transactions?** A: Modern stores offer single-partition and sometimes limited multi-item transactions (DynamoDB, MongoDB), but with cost/latency constraints; cross-partition atomicity at scale still usually means sagas.

**Q: What about schema changes in SQL?** A: Expand–contract migrations with backward-compatible steps handle most evolution online; rigidity is a real cost mainly for genuinely heterogeneous records.

**Q: One database for everything — defend or attack?** A: Attack gently: different datasets have different access patterns; but each extra store adds sync and ops burden, so add stores only when a dataset's pattern clearly mismatches the primary.

## Cheat sheet

- Decide from access patterns + invariants + scale shape, in that order.
- Known key/partition queries + huge writes → wide-column/KV; joins/ad-hoc/ACID → SQL.
- Postgres goes far: indexes, pooling, replicas, partitioning before sharding.
- Polyglot is normal; name the CDC/outbox sync between stores.

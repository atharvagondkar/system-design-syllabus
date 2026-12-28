---
title: Partitioning vs sharding vs federation vocabulary
group: 5 · Databases
order: 98
---
# Partitioning vs sharding vs federation vocabulary

> 5.2 Replication & partitioning · Priority P2
## Definition

Partitioning, sharding, and federation are three distinct ways to split data, and using the words precisely signals whether a design is thought through. Partitioning splits a table into pieces (partitions) managed as one logical table, usually within one database — by range, list, or hash — for manageability, pruning, and maintenance. Sharding splits data across independent database nodes, each a separate database holding a subset, to scale storage and writes beyond one machine. Federation splits by function: different databases for different domains (users DB, orders DB, billing DB), each independently owned and scaled. The three compose: a federated orders database can itself be sharded, and each shard's tables partitioned by month.

## Intuition

Partitioning is organising one filing cabinet with labelled drawers: still one cabinet, but you open only the drawer you need and can discard old drawers wholesale. Sharding is buying more cabinets and deciding which files go in which — now finding a file requires knowing the rule, and questions spanning cabinets get complicated. Federation is giving each department its own cabinet room: accounting's files, HR's files, each managed by its owners, with cross-department questions answered by asking around rather than opening one drawer. Same verb "split", three different axes: within a table, across nodes for scale, across domains for ownership.

## Diagram

```text
Partitioning: one DB, table split into partitions (pruning, lifecycle)
Sharding:     many DBs, each owns a key subset (scale-out writes)
Federation:   split by function/tenant across DBs (orders DB, users DB)
Same word family, different blast radius and query capability.
```

## How it works

**Partitioning (within one database).** Postgres declarative partitioning, MySQL partitioning: one logical table, physical partitions by range (monthly), list (region), or hash. Benefits: partition pruning (queries filtering on the partition key scan only relevant partitions), fast retention (drop/detach old partitions instead of mass DELETE), per-partition indexes and vacuum, and bulk loading into a new partition. Limits: everything still lives on one node (unless partitions are foreign tables), so it does not scale writes beyond that node; unique constraints must include the partition key in Postgres, a real design constraint.

**Sharding (across nodes).** Each shard is an independent database; routing by shard key happens in the application, a proxy (Vitess, ProxySQL), or a distributed layer. Benefits: linear-ish scaling of storage and write throughput, fault isolation per shard. Costs: cross-shard queries/transactions, rebalancing, multiplied operations. Sharding is a scaling decision; partitioning is a data-management decision.

**Federation (by function/domain).** Separate databases per bounded context, aligned with service ownership: the payments service owns its database, orders owns its own. Benefits: independent scaling, schema evolution, technology choice, and blast-radius isolation; teams deploy without coordinating one giant schema. Costs: no cross-domain joins or transactions — integration via APIs, events, and read models; referential integrity across databases is application-enforced. Federation is an ownership/architecture decision, often called database-per-service in microservices vocabulary.

**Vertical vs horizontal.** Horizontal splitting divides rows (partitioning/sharding by key). Vertical partitioning divides columns: hot narrow columns in one table, bulky rarely-read columns (blobs, JSON) in another, or splitting a wide table by access pattern. Vertical federation is the domain split above. Naming the axis prevents the common interview muddle where "partition by user" could mean three different designs.

```
one database, table split by month        -> partitioning (manageability)
same table split across 16 DB nodes       -> sharding (scale)
users/orders/billing in separate DBs      -> federation (ownership)
wide table split into hot/cold columns    -> vertical partitioning
```

**Choosing and composing.** Start federated by domain if services exist; partition large tables by time for retention/pruning; shard only the domains whose write volume or size exceeds one node. A time-series metrics store might federate metrics away from OLTP, shard by tenant, and partition each shard by day — all three splits at once, each for its own reason.

## Worked example (hypothetical)

Hypothetical: a logistics platform. Orders, tracking events, and billing start in one Postgres. Tracking events (GPS pings) grow to 500 million rows/month and swamp backups and vacuum: first partition the events table by month (pruning for recent queries, drop partitions after retention) — still one node. Ping write rate then exceeds the node's capacity: federate tracking into its own store (time-series/wide-column) owned by the tracking service, integrated via events. Orders later exceed single-node writes during peak season: shard orders by customer_id across 8 nodes, each shard's orders table partitioned by month for retention. At each step the split axis matches the problem: manageability → partitioning, domain isolation → federation, node capacity → sharding. Interviewers listen for exactly that mapping instead of "we shard everything".

## Comparisons & trade-offs

| Dimension | Partitioning | Sharding | Federation |
|---|---|---|---|
| Split axis | Within a table, one DB | Across DB nodes | Across domains/services |
| Primary purpose | Pruning, retention, maintenance | Scale storage/writes | Ownership, isolation |
| Cross-piece queries | Transparent, planner-handled | Scatter–gather/application | APIs/events/read models |
| Transactions | Full ACID | Per shard only | Per database only |
| Scaling ceiling | One node | Many nodes | Per-domain, then shard |
| Operational cost | Low | High | Medium (many databases) |

## Failure modes & traps

- **Calling partitioning sharding** and expecting write scaling one node cannot give.
- **Sharding to solve an ownership problem** — federation was the answer; shards multiply ops without isolating domains.
- **Federating prematurely** into dozens of databases whose data must constantly be joined in application code.
- **Partition key not in queries:** no pruning, every query scans all partitions — partitioning as pure overhead.
- **Unique constraints vs partition key** surprises (Postgres requires the partition key in unique indexes).
- **Cross-domain integrity by hope:** federated databases need explicit reconciliation for references between them.

## Interview follow-ups

**Q: Partitioning vs sharding in one line each?** A: Partitioning splits a table within one database for management/pruning; sharding splits data across independent nodes to scale beyond one machine.

**Q: What is federation and when is it right?** A: Separate databases per domain/service for ownership and isolation; right when domains evolve/scale independently and cross-domain joins can become APIs/events.

**Q: Can you combine all three?** A: Yes — federate by domain, shard the hot domain, partition each shard's tables by time; each split solves a different problem.

**Q: Vertical vs horizontal partitioning?** A: Horizontal splits rows by key; vertical splits columns by access pattern (hot narrow vs bulky cold).

**Q: Does partitioning scale writes?** A: Only marginally (index/vacuum locality); the node is still the ceiling — write scaling needs sharding or a different store.

## Deep dive — derivations, edge cases and decision rules

The three splits can be distinguished formally by what they do to three quantities: the largest unit that must fit on one node, the set of queries answerable without coordination, and the failure blast radius. Partitioning within one database changes none of the node-level limits — total data, write throughput, and connection count still bound by one machine — but it changes maintenance cost from $O(\text{table})$ to $O(\text{partition})$: dropping a month of data becomes a metadata operation instead of a `DELETE` scanning and vacuuming billions of rows, and partition pruning reduces a query touching one of $P$ monthly partitions from scanning $O(N)$ rows to $O(N/P)$ plus index descent, provided the predicate includes the partition key in a form the planner can prove. Sharding divides the node-level limits by shard count: storage and write capacity scale roughly linearly in $k$ shards, but any query without the shard key costs $O(k)$ fan-out, and cross-shard atomicity leaves the database entirely. Federation divides by domain instead: each database's limits apply to its own domain, cross-domain queries cost an API or event hop with no transactional guarantee, and the benefit is organisational — schema change rate, deployment cadence, and on-call ownership decouple. Retention arithmetic: growth $g$ rows/day with retention $R$ days gives steady-state $gR$ rows; partitioning makes expiry $O(1)$ per partition instead of perpetual mass deletes and vacuum.

$$\text{pruned scan} \approx \frac{N}{P}, \qquad \text{steady-state rows} = g \times R, \qquad \text{shard capacity} \approx k \times C_{node}$$

**Second worked example (hypothetical).** Take a health-insurance claims platform, distinct from the logistics case above. Claims tables hold 900 million rows growing 1.5 million/day, retained 7 years for regulation; queries almost always filter by claim date within a 90-day window. Partitioning by month gives 84 partitions, pruning cuts typical scans by roughly $84/3 = 28$x, and regulatory purge drops whole partitions. Nothing here needs sharding: write rate is only about 50/s average. Meanwhile the member-eligibility and provider-directory domains change schema weekly under different teams and are read by many services, so they federate into their own databases with published APIs, even though their data is small — the split is about ownership, not size. Sensitivity: if claims ingestion jumped to 20,000 writes/s from real-time hospital feeds, partitioning would not save the single node; the claims domain would then shard by member_id (keeping a member's claim history co-located) while retaining monthly partitioning inside each shard for retention.

**Edge cases and failure analysis.** Partitioning has sharp edges: in PostgreSQL, unique constraints must include the partition key, so a global unique claim number needs a separate mechanism; foreign keys referencing a partitioned table are restricted; and too many partitions (thousands) slow planning because the planner considers each partition, turning simple queries into planning-bound ones. Sharding's vocabulary trap is calling a partitioned table "sharded" and expecting write scaling that never arrives, or calling federation "sharding by function" and then being surprised that cross-domain joins need application code. Federation fails by over-splitting: twelve databases whose data is joined in every request recreate a distributed monolith with network latency and no transactions, strictly worse than the single database it replaced.

**Decision rules.** Partition when a table exceeds roughly 50–100 million rows or tens of GB, queries reliably filter on the partition key, or retention deletes are a recurring operational cost; keep partition count in the tens to low hundreds, each partition ideally 1–50 GB. Shard only when a single node's write throughput, storage, or IOPS is measurably the ceiling — sustained utilisation above roughly 70% after indexing, caching, and replicas — and a shard key exists that keeps at least about 90% of queries single-shard. Federate when domains have different owners, change rates, scaling profiles, or compliance boundaries, and cross-domain access can be expressed as APIs/events with eventual consistency; do not federate domains joined transactionally in the core user flow. Compose in order of increasing cost: partition first (cheapest, reversible), federate by domain as the organisation grows, shard last and only the domains that prove they need it. In interviews and design docs, always name the axis, the key, and the query that stays cheap — "partition claims by month for pruning and retention" is a design; "partition the database" is not.

### Sources

- [PostgreSQL documentation: Table Partitioning](https://www.postgresql.org/docs/current/ddl-partitioning.html)
- [MongoDB Manual: Sharding](https://www.mongodb.com/docs/manual/sharding/)

## Cheat sheet

- Partitioning = drawers in one cabinet (manageability); sharding = more cabinets (scale); federation = department rooms (ownership).
- Match split axis to problem; compose all three when each earns its place.
- Cross-piece cost rises: transparent → scatter–gather → APIs/events.
- Partition key must appear in queries for pruning to help.

---
title: Data model first: entities, keys, access patterns
group: 1 · Interview method & communication
order: 10
---
# Data model first: entities, keys, access patterns

> 1.2 Estimation & API design · Priority P0

## Definition

Data-model-first design means listing entities, their keys and relationships, and the top access patterns (queries with their frequency and latency needs) **before** choosing a database. The access patterns determine partitioning, indexing and denormalisation; the database brand is the last decision, justified by how it serves those patterns.

## Intuition

Databases differ less in features than in which access pattern they make cheap. A relational store makes ad-hoc joins cheap and hot-key writes expensive; a partitioned key-value store makes single-key lookups at huge scale cheap and joins impossible. If you name the product ("use Cassandra") before the queries, you are guessing. If you write the queries first, the store often chooses itself — and the interviewer can follow the derivation.

## Diagram

```text
Access patterns first
  get user by id | list posts by author | search by term
        |                 |                       |
        v                 v                       v
   PK lookup        (author_id, ts) index     inverted index
        +-----------------+-----------------------+
                          v
        Entities + keys chosen to make hot queries cheap
```

## How it works / Formal theory

Method:

```text
1. Entities + attributes (only fields the product needs)
2. Keys: primary key, uniqueness constraints, foreign references
3. Access patterns table: query, frequency, latency, consistency
4. Partition key choice: spreads load, co-locates data read together
5. Indexes/denormalisation per pattern; write amplification accounted
6. Only then: store selection
```

Access pattern table example shape:

```text
pattern                     | QPS   | key used            | consistency
get user profile            | 50k   | user_id             | eventual ok
list user's posts (recent)  | 30k   | (user_id, ts desc)  | read-your-writes
get post by id              | 80k   | post_id             | eventual ok
count followers             | 10k   | user_id counter     | stale 60s ok
```

Key design rules: partition key should have high cardinality and even access distribution; sort/clustering key encodes the dominant ordering (usually time descending). Avoid monotonic partition keys (timestamp alone) that funnel all writes to one partition. Denormalisation trades write amplification for read speed:

```text
read cost saved  = reads/day x join/lookup cost avoided
write cost added = writes/day x copies maintained
denormalise when read:write ratio and latency target justify copies
```

Normalisation remains right when data changes often and reads are modest: one source of truth, joins at query time. The ratio from workload characterisation decides.

ID generation is part of the model: auto-increment leaks volume and serialises inserts; UUIDs are uncoordinated but random (index fragmentation); time-ordered IDs (ULID/Snowflake-style: timestamp + worker + sequence) sort by creation and shard cleanly.

## Worked example (hypothetical)

Hypothetical photo app: entities User, Photo, Follow, Like. Patterns (hypothetical): profile by user_id (50k QPS), user's photos newest-first (30k), photo by id (80k), followers list (5k), like count (20k, stale ok).

```text
users:   PK user_id | name, avatar_url, follower_count (async-maintained)
photos:  PK photo_id | owner_id, urls, created_at, like_count (sharded counter)
photos_by_user: PK (user_id, created_at desc) -> photo_id   [denormalised index]
follows: PK (follower_id, followee_id); reverse index for followers list
```

Partition photos_by_user by user_id: a celebrity's photo list is one hot partition for reads — served via cache, since reads are cacheable and writes are rare. Like counts use sharded counters (photo_id, shard 0..15) summed and cached, because one viral photo would otherwise serialise 10k increments/s on a row. Store choice follows: key-value/wide-column fits single-key patterns at 100k+ QPS; a relational store fits if scale were 100x smaller and joins (mutual friends) mattered.

## Comparisons & trade-offs

| Approach | Strength | Weakness |
|---|---|---|
| Normalised relational | Integrity, flexible queries | Joins/updates costly at huge scale |
| Denormalised key-value | Predictable single-key latency | Write amplification, stale copies |
| Document model | Aggregate read in one fetch | Cross-aggregate queries painful |
| Wide-column | Time-series per entity, huge writes | Query flexibility minimal |
| Graph store | Traversal queries | Poor at bulk scans, niche ops |

## Failure modes & traps

- **Database-first answers**: naming a store before a single query is listed.
- **Partition key = timestamp**: all current writes land on one partition (hot tail).
- **Unbounded lists in one row/partition**: a user's million-item history in one partition breaks size limits; paginate by sort key.
- **Counters on hot rows**: serialised increments; shard or aggregate asynchronously.
- **Forgetting secondary patterns**: admin lookup by email, abuse review by IP — each needs an index or a scan story.

## Interview follow-ups

**Q: How do you choose a partition key?**
A: High cardinality, even distribution, matches the dominant query's equality filter, co-locates data read together.

**Q: When is denormalisation wrong?**
A: When the copied field changes frequently (display name in every post) and reads are modest — update cost and staleness dominate.

**Q: UUID vs Snowflake IDs?**
A: UUID needs no coordination but random order hurts index locality; Snowflake sorts by time and embeds shard/worker bits.

**Q: New access pattern arrives later. Cost?**
A: New index or materialised view built by backfill; in key-value stores that is a data migration, so enumerate patterns early.

**Q: Where do relationships (follows) live at scale?**
A: Adjacency lists partitioned by user, both directions materialised if both are queried; graph DB only for deep traversals.

## Deeper mechanics

Two further modelling decisions repay attention. First, deletion and lifecycle: soft deletes (tombstone flag plus purge job) preserve audit and undo but complicate uniqueness constraints and inflate indexes; hard deletes are simpler but make recovery and compliance queries harder. Decide per entity, and model retention explicitly — a messages table growing 4 TB/day needs a partition-drop or tiering story, not a DELETE job scanning petabytes. Second, multi-tenancy: a tenant_id leading the partition key gives isolation, per-tenant limits and easy data export/deletion, at the cost of hot tenants skewing partitions. Relatedly, derived data (counts, feeds, search documents) should be modelled as rebuildable projections of a source of truth, with a stated rebuild procedure and lag budget. If a projection cannot be rebuilt from primary data or an event log, it has silently become a second source of truth, and every future migration inherits that ambiguity. Naming the source of truth per entity is a one-sentence habit that prevents a class of consistency arguments later.

## Deep dive — derivations, edge cases and decision rules

### Partition mathematics: cardinality, skew and scatter-gather

A partition key succeeds when load spreads evenly and the dominant query touches one partition. If traffic distributes over $P$ partitions with the hottest receiving fraction $p_{\max}$, then sustainable throughput is capped at $\mu_{\text{partition}} / p_{\max}$, regardless of fleet size. Uniform keys give $p_{\max} \approx 1/P$ and near-linear scaling; a celebrity key carrying $5\%$ of reads caps the system at twenty times one partition's throughput even with thousands of partitions provisioned. Cardinality alone does not save you — a key can have millions of distinct values while access concentrates on a handful — so estimate the access distribution, not just the value count. The dual cost is scatter-gather: a query without the partition key fans out to all $P$ partitions, inheriting the slowest tail. Modelling is choosing, per pattern, between concentration and fan-out.

Denormalisation has an equally explicit balance. Maintaining $c$ copies of a field costs $c$ writes per update and risks $c$ chances of divergence, while saving a join or lookup on each of $R$ reads per write:

$$
\text{denormalise if} \quad R \times \text{cost}_{\text{lookup saved}} \;>\; c \times \text{cost}_{\text{copy write}} + \text{cost}_{\text{staleness}}.
$$

At a read-to-write ratio of $400{:}1$, copying an author's display name into every post is obviously profitable; if the name changes hourly and is read twice per change, the same copy is a liability. The inequality, evaluated with the pattern table's QPS column, is the whole argument.

### Second worked example and sensitivity (hypothetical)

Hypothetical ride-hailing data model: patterns are fetch rider profile ($30{,}000$ QPS), list a rider's recent trips ($8{,}000$ QPS), fetch trip by ID ($25{,}000$ QPS), find drivers near a point updating every 4 seconds ($200{,}000$ location writes/s from $800{,}000$ online drivers), and match requests peaking at $5{,}000$/s in one city during rain. Partitioning trips by rider ID serves the first two patterns from single partitions and keeps each rider's history co-located, but trip-by-ID then needs a secondary index or a denormalised trips-by-id table, doubling trip writes — cheap at these rates. Driver location is the sensitive term: partitioning by geohash cell concentrates downtown cells at peak hour, so a cell receiving $2\%$ of location writes absorbs $4{,}000$ writes/s on one partition while rural cells idle. Sensitivity: lengthening the location interval from 4 to 10 seconds cuts writes to $80{,}000$/s and eases hot cells proportionally, at the cost of staler matching; splitting hot cells adaptively keeps freshness but complicates the matching query's neighbour search. Choosing the interval and cell size from the write-rate arithmetic, rather than from habit, is the modelling skill on display.

### Edge cases and failure analysis

Unbounded partition growth is the classic slow failure: keying messages by conversation works until one group chat accumulates tens of millions of rows in a single partition, exceeding size limits and making compaction and repair of that partition a cluster-wide event; bucketing by time period bounds partition size at the cost of multi-bucket reads for long histories. Secondary indexes fail quietly at scale when a low-cardinality indexed value, such as a status flag, concentrates writes and reads onto few index partitions. Tombstones from deletes accumulate in log-structured stores and slow reads until compaction purges them, so delete-heavy models need explicit lifecycle design. Cross-entity invariants — a booking and its payment, an order and its inventory decrement — cannot be enforced by key design alone; they need transactions within a partition boundary, which argues for co-locating entities that must change atomically, or a saga with compensating actions when they cannot be. Finally, modelling only today's patterns guarantees a painful backfill when tomorrow's pattern arrives, because building a new denormalised table over petabytes while serving traffic is a migration project, not a schema tweak.

### Decision rules and thresholds

List access patterns with QPS, latency, and consistency before naming any store, and let the top three patterns by load choose the partition and sort keys. Require the partition key to match the dominant query's equality filter, estimate $p_{\max}$ under skew rather than assuming uniformity, and bucket or shard any key expected to exceed roughly a tenth of total traffic or a few hundred megabytes per partition. Denormalise when the read-to-write ratio clears the copy-cost inequality with margin, and name the rebuild procedure for every derived copy. Co-locate data that must transact together; accept eventual consistency and reconciliation everywhere else. If a proposed model cannot state, per pattern, which partition is touched and what saturates first at $10\times$, it is a diagram, not a data model.

### Sources

- Amazon DynamoDB Developer Guide, NoSQL design and data modelling: https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/bp-modeling-nosql.html
- PostgreSQL Documentation, Indexes: https://www.postgresql.org/docs/current/indexes.html

## Cheat sheet

- Entities → keys → access patterns (QPS, latency, consistency) → store.
- Partition key: high cardinality, even spread, matches main query.
- Sort key encodes ordering, usually time-descending; paginate with cursors.
- Denormalise when read savings × ratio beat write amplification.
- Hot counters shard; monotonic keys hotspot; time-ordered IDs sort and shard.

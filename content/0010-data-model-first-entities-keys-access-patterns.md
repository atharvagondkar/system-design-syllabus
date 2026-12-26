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

## Cheat sheet

- Entities → keys → access patterns (QPS, latency, consistency) → store.
- Partition key: high cardinality, even spread, matches main query.
- Sort key encodes ordering, usually time-descending; paginate with cursors.
- Denormalise when read savings × ratio beat write amplification.
- Hot counters shard; monotonic keys hotspot; time-ordered IDs sort and shard.

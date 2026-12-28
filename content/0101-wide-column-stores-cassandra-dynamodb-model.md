---
title: Wide-column stores (Cassandra/DynamoDB model)
group: 5 · Databases
order: 101
---
# Wide-column stores (Cassandra/DynamoDB model)

> 5.3 Database types & specialised stores · Priority P0
## Definition

Wide-column stores organise data by partition key and clustering keys: all rows sharing a partition key are stored together, sorted by clustering columns, and each row can carry a sparse, varying set of columns. Cassandra and DynamoDB are the exemplars, with different surfaces — Cassandra exposes CQL tables with partition/clustering keys and tunable consistency; DynamoDB exposes items under partition/sort keys with provisioned/on-demand capacity and global secondary indexes. Both are built for massive, predictable access patterns: queries must be designed first, and tables shaped to serve exactly those queries.

## Intuition

A relational table is a spreadsheet you can interrogate any way you like, paying join/scan costs at query time. A wide-column table is a set of pre-sorted filing drawers: the partition key chooses the drawer, clustering keys order the folders inside, and a query is fast precisely because it opens one drawer and reads folders in order. Ask a question the drawers were not organised for — find all folders mentioning a word — and you are opening every drawer. Query-first design is not a slogan; it is the physical reality of the storage layout.

## Diagram

```text
Partition key --> rows stored together, sorted by clustering keys
  (user_id, ts DESC): one partition = one user's timeline, range scan
Cassandra: RF=3, per-query consistency (ONE/QUORUM/LOCAL_QUORUM)
DynamoDB: partition+sort key; per-partition-key throughput ceilings
```

## How it works

**Data model.** Primary key = partition key + clustering columns. The partition key is hashed to determine node placement (Cassandra token ring; DynamoDB internal partitioning); rows within a partition are stored sorted by clustering keys, enabling efficient range scans inside a partition (`WHERE user_id = ? AND ts BETWEEN ...`). Columns beyond the key are sparse — rows need not share the same set — and updates are upserts at cell level with timestamps. Storage engines are LSM-based, so writes are sequential and compaction reclaims overwritten cells and tombstones.

**Query-first table design.** Enumerate access patterns, then create one table (Cassandra) or index (DynamoDB GSI) per pattern, duplicating data across tables as needed. Denormalisation is the norm: a messages-by-conversation table and a conversations-by-user table hold overlapping data written by the application or streams. Joins do not exist; if a screen needs data from two patterns, it makes two queries or the data was pre-joined at write time.

```
-- Cassandra: messages in a conversation, newest first
CREATE TABLE messages_by_conversation (
  conversation_id uuid, ts timestamp, message_id uuid,
  sender_id uuid, body text,
  PRIMARY KEY (conversation_id, ts, message_id)
) WITH CLUSTERING ORDER BY (ts DESC);
-- query: WHERE conversation_id = ? AND ts < ? LIMIT 50  (one partition)
```

**Consistency tuning.** Cassandra: per-query consistency levels (ONE, QUORUM, ALL, LOCAL_QUORUM) over replication factor, typically RF=3 with LOCAL_QUORUM reads/writes. DynamoDB: eventually consistent reads by default, strongly consistent reads per request, transactions for limited multi-item atomicity. Both resolve concurrent cell writes by last-write-wins timestamps (Cassandra) or item-level semantics (DynamoDB), so application design must tolerate or avoid concurrent writes to the same cell/item.

**Capacity and partition limits.** A partition has practical size/throughput ceilings — exceeding about 1,000 write units / 3,000 read units per second for a single DynamoDB partition key value can throttle regardless of table capacity ([AWS partition-key guidance](https://aws.amazon.com/blogs/database/choosing-the-right-dynamodb-partition-key)); very large Cassandra partitions (order of 100 MB+ or millions of rows, workload-dependent) degrade repair and reads. Hot partitions and unbounded partitions (one user accumulating years of events in one partition) are the twin design failures; bucket by time (`(user_id, month)`) to bound partition size.

**Secondary indexes** exist but are local/global with caveats: Cassandra secondary indexes scatter-gather and suit low-cardinality columns on small clusters; DynamoDB GSIs are separate replicated structures with their own capacity and eventual consistency. Prefer designing base tables for primary patterns and treating indexes as supplements.

## Worked example (hypothetical)

Hypothetical: a chat system, 100 million messages/day (~1,200/sec average, 6,000 peak), history queries fetch latest 50 messages per conversation, inbox queries list a user's conversations by recency. Table 1: `messages_by_conversation` partitioned by conversation_id, clustered by ts DESC — history is one partition read. Table 2: `inbox_by_user` partitioned by user_id, clustered by last_activity DESC, storing conversation metadata and unread counts — inbox is one partition read. Sending a message writes Table 1 plus updates Table 2 rows for participants (fan-out on write, bounded by group size; mega-groups switch to fan-out on read). A celebrity conversation with 10,000 messages/sec would hotspot one partition: bucket by `(conversation_id, hour)` and merge recent buckets on read. Retention via TTL on message rows creates tombstones; compaction strategy and TTL alignment (time-window compaction) keep that manageable.

## Comparisons & trade-offs

| Dimension | Wide-column | Relational | Document |
|---|---|---|---|
| Access model | Partition + clustering order | Any query, joins | Document fields, indexes |
| Design method | Query-first, table per pattern | Normalise, query later | Aggregate-first |
| Write scaling | Horizontal, LSM appends | Single-node ceiling | Sharding |
| Consistency | Tunable/eventual, LWW cells | Strong ACID | Replica-set majority |
| Ad-hoc queries | Poor; new table needed | Excellent | Moderate (pipeline) |
| Best fit | Feeds, messaging, time-series at scale | Invariants, reporting | Variable-shape aggregates |

## Failure modes & traps

- **Modelling entities instead of queries,** then discovering primary access patterns scatter-gather or need filtering scans.
- **Unbounded partitions** (all events for a user forever) degrading reads, repair, and compaction.
- **Hot partitions** from celebrity keys or monotonic partition keys.
- **ALLOW FILTERING / full scans** in Cassandra papering over wrong table design until production load arrives.
- **Tombstone accumulation** from TTLs and deletes without compaction strategy to match (time-window compaction for TTL data).
- **LWW surprises:** concurrent updates to the same cell silently discarding one writer's change.

## Interview follow-ups

**Q: Partition key vs clustering key?** A: Partition key decides node placement and which rows co-locate; clustering keys sort rows within the partition and enable range scans there.

**Q: Why one table per query?** A: No joins and no efficient ad-hoc access; each table's key layout physically pre-sorts data for one access pattern, duplicating data across patterns.

**Q: How do you bound partition size?** A: Add a bucket component (time window) to the partition key and merge buckets on read when needed.

**Q: Consistency choices?** A: RF=3 with quorum reads/writes for balance; ONE for latency/availability with staleness; understand LWW cell resolution either way.

**Q: When is wide-column wrong?** A: Ad-hoc queries, joins, strong multi-row transactions, or modest scale where relational simplicity wins.

## Deep dive — derivations, edge cases and decision rules

### Mechanism: quorum arithmetic and partition physics

With replication factor $RF$ and write/read consistency $W$ and $R$ replicas acknowledged, strong (read-your-write across replicas) overlap requires $W+R>RF$, because any read set and write set must then intersect in at least $W+R-RF$ nodes. For the canonical $RF=3$, $W=R=2$ (QUORUM/QUORUM) the intersection is exactly one node, which carries the newest timestamped cell. Dropping to $W=1, R=1$ removes that guarantee: a read can hit either of the two replicas that missed the write, so staleness probability under uniform replica choice is roughly $2/3$ immediately after the write, decaying as anti-entropy and read repair propagate it. Latency is governed not by the mean replica but by the $W$-th fastest acknowledgement, so quorum latency approximates the second order statistic of three replica latencies; one slow node in another availability zone therefore sets the tail. Partition placement is a hash of the partition key onto a token ring, while clustering keys only order rows inside that partition, which is why a range predicate on a clustering column is a contiguous disk scan but the same predicate without the partition key is a full scatter-gather.

$$
P(\text{stale read}\mid RF=3,W=1,R=1)\approx \frac{RF-W}{RF}=\frac{2}{3},\qquad W+R>RF \Rightarrow \text{overlap}\ge W+R-RF
$$

### Second worked example (hypothetical): IoT telemetry sensitivity

Hypothetical: 2 million sensors each emit one 200-byte reading every 30 seconds, i.e. about $66{,}700$ writes/sec, queried as "last 24 hours for sensor X". Partitioning by `sensor_id` alone gives each partition $2{,}880$ rows/day and grows without bound: after one year a partition holds about $1.05$ million rows and roughly $210$ MB before replication, so repair streaming and compaction of that partition become multi-minute operations and a single sensor's read must skip over a year of cells. Bucketing by `(sensor_id, day)` caps a partition at $2{,}880$ rows ($\approx 0.6$ MB); a 24-hour query touches at most two day-buckets and merges them client-side. Sensitivity: if the emit interval tightens to 5 seconds, ingest rises sixfold to $400{,}000$ writes/sec and a day-bucket holds $17{,}280$ rows ($\approx 3.5$ MB) — still healthy — whereas the unbucketed design reaches $210$ MB in two months. Conversely bucketing by hour at the original rate creates $48$ million tiny partitions per day across the fleet, inflating partition-index and compaction metadata for no read benefit, because queries span 24 hours anyway. The bucket width should match the dominant query window, not the ingest rate.

### Edge cases and failure analysis

Tombstones are the silent killer: a TTL or delete writes a marker that must be retained until `gc_grace_seconds` passes and compaction merges it with the data it shadows; reading a partition where 90% of cells are tombstoned can scan ten times the live data and trip tombstone-overflow thresholds. Last-write-wins resolves concurrent cell updates by timestamp, so clock skew between application servers can make a causally later write lose to an earlier one stamped by a fast clock. In DynamoDB, adaptive capacity eventually rebalances a hot partition but only after throttling has already occurred, and a global secondary index whose partition key is low-cardinality (say, `status = OPEN` for most items) throttles writes to the base table itself. Large partitions also break repair: Merkle-tree comparison and streaming are per-partition, so one 500 MB partition dominates repair time for its whole token range.

### Decision rules and thresholds

Keep Cassandra partitions under roughly 100 MB and a few hundred thousand rows; bucket by time when projected size crosses that within the retention period. Treat a single DynamoDB partition-key value sustaining more than about 1,000 write units/sec or 3,000 strongly consistent read units/sec as a redesign trigger, not a capacity purchase. Use $RF=3$ with LOCAL_QUORUM as the default; drop to $W=1$ only when the application provably tolerates the $2/3$ immediate-staleness window above and can reconcile. If more than about 20% of queries need a non-key predicate, the access patterns have outgrown the model — add a table per pattern or move that query to search/analytics rather than reaching for filtering scans.

### Sources

- [Apache Cassandra documentation](https://cassandra.apache.org/doc/latest/)
- [Amazon DynamoDB](https://aws.amazon.com/dynamodb/)

## Cheat sheet

- Query-first: partition key = drawer, clustering keys = order inside.
- One table/index per access pattern; denormalise deliberately.
- Bound partitions by bucketing; watch hot partitions and tombstones.
- Tunable consistency + LWW: design writes to avoid same-cell races.

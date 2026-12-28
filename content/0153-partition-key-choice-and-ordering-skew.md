---
title: Partition key choice and ordering/skew
group: 7 · Async & streaming
order: 153
---
# Partition key choice and ordering/skew

## Definition
A partition key is the field whose hash (or range) decides which partition of a topic, table, or shard receives a record. In Kafka, all records with the same key go to the same partition (while partition count is fixed), so ordering is guaranteed only within that key's partition, never across the whole topic. The same choice in DynamoDB, Cassandra, or a sharded database also decides load distribution: a key with few distinct values, or one very popular value, creates a hot partition while others idle.

## Intuition
Think of checkout lanes where everyone with the same surname must use the same lane so their receipts stay in sequence. If surnames are evenly spread, lanes balance. If half the customers share one surname, that lane queues while others are empty, and adding lanes does not help that surname. Partitioning therefore trades two things against each other: the ordering and locality you get by co-locating related records, and the parallelism you lose when related records are concentrated.

## Diagram

```text
Record key --hash--> partition (Kafka: murmur2 mod partition count)
  Same key: same partition, ordered. Null key: sticky batching.
Skewed key (one celebrity/tenant): hot partition, consumer lag
Fix: composite key, key salting + merge, more partitions (ordering cost).
```

## How it works / Formal theory
Kafka's default partitioner hashes the key with murmur2 and takes it modulo the partition count; a null key uses a sticky round-robin strategy that fills batches before rotating. Ordering per key holds only if the producer does not reorder retries — set `max.in.flight.requests.per.connection` appropriately (Kafka's idempotent producer preserves order with up to 5 in flight) and `enable.idempotence=true`. Consumer parallelism is capped by partition count: extra consumers in a group sit idle.

Skew is quantified by comparing the busiest partition to the mean:

```
mean_load = total_rate / partitions
skew_ratio = max_partition_rate / mean_load
usable_parallelism <= total_rate / max_partition_rate   # the hot partition is the ceiling
```

A skew ratio near 1.0 is healthy; above roughly 2, tail latency and consumer lag concentrate on one partition. Cardinality matters too: with K distinct keys and P partitions, if K < P some partitions can never receive data under pure key hashing. Remedies include choosing a higher-cardinality key (user_id instead of country), salting a hot key (`key#0`..`key#15`) and merging on read, splitting a celebrity key onto a dedicated topic, or using a composite key such as `(tenant_id, user_id)` when ordering is only needed per user within a tenant. Increasing partition count later breaks key-to-partition mapping for existing keys, so ordering across the change is lost unless you migrate to a new topic.

## Worked example
Hypothetical: an orders topic receives 120,000 events/sec across 60 partitions, so mean load is 2,000/sec per partition. Keying by `merchant_id` looks natural for per-merchant ordering, but the largest merchant generates 30% of traffic: 36,000/sec lands on one partition, a skew ratio of 18. A single consumer task processing 5,000/sec falls behind by 31,000/sec, accumulating about 111 million messages of lag per hour on that partition while 59 partitions are nearly empty. Re-keying by `order_id` balances load but loses per-merchant order. Keying by `(merchant_id, order_id)` also balances, and per-order ordering — the actual requirement, since an order's created/paid/shipped events must stay sequenced — is preserved. If per-merchant aggregates are needed, a stream processor re-partitions by merchant after a pre-aggregation step that cuts volume 50:1, so the hot key becomes 720/sec and fits.

## Comparisons & trade-offs

| Key choice | Ordering kept | Balance | Cost |
|---|---|---|---|
| Entity id (order_id, user_id) | Per entity | Usually good if many entities | Cross-entity order lost |
| Tenant/merchant id | Per tenant | Poor with big tenants | Hot partition, lag |
| Null / round-robin | None | Best | Consumers must tolerate any order |
| Salted hot key | Per salt bucket only | Good | Read-side merge, dedupe complexity |
| Composite (tenant, entity) | Per entity in tenant | Good | Tenant-level scans scatter |

## Failure modes & traps
- Assuming topic-wide ordering: Kafka never provides it; a global sequence needs one partition and caps throughput at one consumer.
- Low-cardinality keys such as `status` or `country` with 200 partitions: most partitions stay empty forever.
- Celebrity keys: one viral post, one giant tenant, one test account sending synthetic load.
- Adding partitions to fix skew: the hot key still hashes to one partition; you only spread the other keys thinner.
- Keying by a field that changes, like email, splitting one entity's history across partitions.
- Forgetting that partition count also caps consumer parallelism and multiplies file handles, replication traffic, and leader-election time.

## Interview follow-ups
**Q1: Your topic has 100 partitions but lag grows on one. First checks?** Compare per-partition rates and key distribution; a skew ratio well above 2 points to a hot key, not undersized consumers. Adding consumers cannot split one partition.
**Q2: How do you keep per-user ordering and still scale past one user's volume?** If one user truly exceeds a partition, ordering and parallelism conflict; salt the key and resequence with per-user sequence numbers at the consumer, accepting buffering.
**Q3: What breaks when partition count increases?** The hash modulo changes, so a key moves partition; consumers may see newer events before older ones still in the old partition. Migrate via a new topic or accept a bounded disorder window.
**Q4: When is a null key correct?** When events are independent (metrics, clicks for aggregate counting) and balance matters more than sequence.

## Deep dive — derivations, edge cases and decision rules

Hash partitioning is a balls-into-bins process, and its imbalance can be derived rather than guessed. Throw $K$ equally weighted keys into $P$ partitions uniformly at random; the expected load per partition is $K/P$, but the maximum load concentrates above the mean. For $K = P$ the classic result is a maximum bin load of about $\ln P / \ln \ln P$ — with 1,000 keys and 1,000 partitions, the busiest partition holds roughly 4–5 keys while the mean is 1, even with a perfect hash and perfectly uniform keys. Imbalance shrinks only when keys per partition grow: by a Chernoff bound, the relative deviation of a partition's share falls like $\sqrt{P/K}$, so $K = 100P$ keys gives typical deviations near 10%, while $K = 4P$ leaves deviations around 50%. Cardinality is therefore a quantitative requirement, not a qualitative preference.

$$
\Pr\!\left[X_i \ge (1+\delta)\frac{K}{P}\right] \le \exp\!\left(-\frac{\delta^2 K}{3P}\right), \qquad \text{usable parallelism} \le \frac{\lambda_{\text{total}}}{\lambda_{\text{max partition}}}
$$

Weighted keys break the uniform assumption entirely. If key popularity follows a Zipf-like distribution, the top key alone can exceed a whole partition's fair share, and no hash function fixes that because the key is indivisible: ordering for that key serialises its traffic onto one partition, one consumer, and (in DynamoDB or Cassandra) one storage node. Salting a hot key into $S$ buckets divides its rate by roughly $S$ but converts per-key ordering into $S$ independent orderings that a reader must merge, and the merge is only correct if records carry sequence numbers or timestamps trustworthy enough to resequence. There is also a second-order effect: partition count multiplies fixed costs — file handles, replication connections, leader elections, and per-partition consumer state — so $P$ in the thousands per broker slows failover measurably.

**Second worked example (hypothetical).** A hypothetical multiplayer game emits 90,000 events/sec keyed by `match_id` across 90 partitions: mean 1,000/sec per partition. A tournament final match generates 18,000 events/sec from spectators' reactions, all one key, so one partition receives 18× the mean and its consumer, capable of 4,000/sec, falls behind by 14,000/sec — about 50 million events of lag per hour — while total cluster utilisation looks like a comfortable 25%. Sensitivity: salting only spectator-reaction events by `match_id#0..7` spreads that key to 2,250/sec per bucket, within consumer capacity, at the cost of merging eight sub-streams for the reaction counter (acceptable, since counts commute). Salting by 4 instead gives 4,500/sec per bucket, still above the 4,000/sec consumer ceiling once background load is added — the salt factor must satisfy $S \ge \lambda_{\text{hot}} / (\mu_{\text{consumer}} - \lambda_{\text{background}})$, here $18{,}000/(4{,}000-1{,}000) = 6$, so 8 is the smallest power-of-two choice with headroom. Note that doubling partitions to 180 without salting changes nothing for the hot match: it still hashes to exactly one partition.

Edge cases hide in key semantics rather than volume. A key that is unique per record (a UUID event id) balances perfectly but provides no useful ordering and destroys locality for joins and compaction — a compacted topic keyed by unique ids never compacts. Null keys in Kafka get sticky batching, which balances throughput but can still skew if producers are few, since each producer sticks to one partition per batch window. Composite keys must be checked component by component: `(country, user_id)` is fine, but if the hash uses only a prefix in some systems (Cassandra partition key vs clustering columns), the effective key is just `country`. Time-based keys (`date`) concentrate all current writes on one partition — the classic hot-partition anti-pattern in time-series tables — unless bucketed. Finally, key distributions drift: a tenant that is 2% of traffic at launch can be 40% after one enterprise deal, so skew is a monitored property, not a design-time constant.

Decision rules: require distinct keys $K \ge 50$–$100 \times P$ for hash balance within roughly ±15%; measure skew ratio (max/mean partition rate) continuously and investigate above 1.5, act above 2. Before choosing a key, estimate the largest single key's share; if it exceeds $1/P$ of traffic by more than the consumer headroom allows, plan salting or a dedicated path from day one. Size $P$ for target throughput divided by per-partition consumer throughput, times a growth factor of 2–3, because increasing $P$ later remaps keys and breaks ordering across the change. Never key by a mutable field, a low-cardinality status, or a bare timestamp.

### Sources

- [Apache Kafka documentation](https://kafka.apache.org/documentation/)
- [Amazon DynamoDB partitions and data distribution](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/HowItWorks.Partitions.html)

## Cheat sheet
- Ordering scope = one partition = one key value; never topic-wide.
- Skew ratio = max partition rate / mean rate; investigate above ~2.
- Consumer parallelism ≤ partition count.
- High cardinality + even popularity is the ideal key; check both.
- Salting spreads a hot key but pushes merge/resequencing to readers.
- Partition-count increases remap keys and break per-key ordering across the change.

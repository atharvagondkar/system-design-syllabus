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

## Cheat sheet
- Ordering scope = one partition = one key value; never topic-wide.
- Skew ratio = max partition rate / mean rate; investigate above ~2.
- Consumer parallelism ≤ partition count.
- High cardinality + even popularity is the ideal key; check both.
- Salting spreads a hot key but pushes merge/resequencing to readers.
- Partition-count increases remap keys and break per-key ordering across the change.

---
title: Hot partitions and shard-key pitfalls
group: 5 · Databases
order: 95
---
# Hot partitions and shard-key pitfalls

> 5.2 Replication & partitioning · Priority P0
## Definition

A hot partition is a shard or partition receiving disproportionately more traffic or data than its peers, becoming the system's bottleneck while other nodes sit underused. It arises from shard-key pitfalls: low-cardinality keys, skewed popularity (the celebrity problem), time-based keys concentrating current writes, or a single tenant outgrowing its shard. Because throughput of the whole system is capped by the hottest partition, hot partitions quietly negate the scaling sharding was supposed to provide, and they must be designed against, detected, and mitigated.

## Intuition

Sharding divides a highway into lanes, but traffic chooses lanes by destination, not by your lane markings. If one destination — a celebrity account, today's date, the biggest tenant — attracts half the traffic, its lane gridlocks while others flow freely. Adding more lanes does not help the gridlocked one. The fixes all amount to splitting the popular destination across lanes (salting, sub-sharding), diverting its traffic to a cache or replica set, or choosing lane markings (shard keys) that destinations cannot concentrate on.

## Diagram

```text
Shard key = celebrity_id / today's date / single tenant
  All hot traffic --> Shard 7 (saturated)   Shards 1-6,8 idle
Fixes: higher-cardinality key, write sharding (key#bucket + merge),
       cache hot reads, split hot partition, rate-limit the tenant.
```

## How it works

**Sources of hotness.** (1) Popularity skew: one key (celebrity user, viral post) receives orders of magnitude more reads/writes than median keys. (2) Temporal concentration: shard key includes date/time, so all current writes land on the newest partition; similarly auto-increment keys with range sharding. (3) Low cardinality: sharding by country/status/type yields few, uneven partitions. (4) Tenant skew: one enterprise tenant is 40% of load. (5) Monotonic keys in range-partitioned stores (timestamp primary keys in Cassandra/DynamoDB) — writes always target the same range/partition.

**Detection.** Per-partition metrics: request rate, throttling events, partition size, CPU/IO per node, and key-level sampling of top keys by traffic. Managed stores surface this (DynamoDB Contributor Insights, Cassandra partition histograms); self-hosted systems need explicit instrumentation. Alert on max/mean partition load ratio, not just averages — averages hide hot spots by construction.

**Mitigations, by mechanism:**

- **Key salting / write sharding:** append a random or hashed suffix bucket to the hot key (`post:123#0` … `post:123#15`), spreading writes across 16 partitions; reads aggregate across buckets, paying read amplification for write spread. Choose bucket count from the hot key's rate divided by per-partition capacity.
- **Sub-sharding the entity:** split a mega-conversation/tenant by time window or member subset so no single partition holds its whole traffic.
- **Caching the hot key:** read-hot celebrities belong in CDN/Redis with request coalescing; the partition then sees only cache misses.
- **Adaptive / on-demand capacity and burst allowances** (managed stores) absorb short spikes but not sustained skew.
- **Better shard key:** include a high-cardinality component (user_id within tenant, device_id within fleet) so natural traffic spreads; composite keys `(tenant_id, user_id)` hashed together balance while retaining tenant locality options.
- **Isolation:** move the giant tenant to dedicated shards (directory-based routing), protecting everyone else — noisy-neighbour containment.

```
salting maths (hypothetical):
  hot key writes = 40,000/sec; per-partition sustainable = 5,000/sec
  buckets needed >= 40,000 / 5,000 = 8  -> use 16 for headroom
  read cost: aggregate 16 buckets (or maintain a rolled-up counter async)
```

**Read vs write hotness differ.** Read-hot keys are cacheable and replicable; write-hot keys are the hard case because every write must land somewhere authoritative and ordering/atomicity per key may matter (counters, inventory). For counters, approximate/async aggregation or sharded counters with periodic rollup trade exactness for spread. For ordered streams (one conversation), sub-sharding by time preserves order within windows while spreading load.

## Worked example (hypothetical)

Hypothetical: a live-streaming chat, messages sharded by channel_id. A championship final channel generates 60,000 messages/sec while median channels do 5/sec; its partition throttles, messages drop, and the node hosting it saturates CPU, degrading co-located channels. Short-term: salt the hot channel into 32 write buckets by hash of message_id, readers merge buckets by timestamp — chat tolerates slight reordering, and a sequencing service can assign order if needed. Read side: the channel's recent-messages view is cached and fanned out via pub/sub rather than read from the partition per viewer. Long-term: detect channels crossing a rate threshold and automatically switch them to salted mode, and cap per-partition load by placing fewer virtual buckets on nodes hosting known-hot partitions. The generalisable answer: measure per-partition, split the hot key, cache the read path, automate the switch.

## Comparisons & trade-offs

| Mitigation | Spreads writes | Read cost | Complexity | Best for |
|---|---|---|---|---|
| Salting/write sharding | Yes, by bucket count | Aggregate N buckets | Medium | Hot counters, channels |
| Caching hot key | No (reads only) | Lower | Low | Celebrity reads |
| Sub-shard by time/subset | Yes | Windowed queries | Medium | Mega-tenants, streams |
| Dedicated shard isolation | Contains blast radius | Unchanged | Medium | Giant tenant |
| Better composite key | Prevents recurrence | Unchanged | Design-time only | New systems |
| Async aggregation | Yes, via queue | Stale totals | Medium | Counts, metrics |

## Failure modes & traps

- **Averages hiding hot spots:** cluster CPU at 40% while one node is at 100% and throttling.
- **Salting everything pre-emptively:** paying read aggregation costs on keys that were never hot.
- **Timestamp/sequence shard keys** guaranteeing a permanent write hot spot at the newest partition.
- **Cache stampede on the celebrity key** when its cache entry expires — coalesce and stagger TTLs.
- **Fixing reads, ignoring writes:** CDN solves celebrity reads; comment/like writes to the same key still melt one partition.
- **Noisy-neighbour coupling:** hot partition's node degradation hurting unrelated tenants sharing it.

## Interview follow-ups

**Q: What causes hot partitions?** A: Popularity skew, temporal/monotonic keys, low-cardinality shard keys, and giant tenants — any key distribution where traffic concentrates instead of spreading.

**Q: How do you fix a write-hot key?** A: Salt/sub-shard it across buckets and aggregate on read, or queue and aggregate asynchronously if exactness can lag; caching alone does not spread writes.

**Q: Celebrity read problem?** A: Cache aggressively with coalescing and possibly replicate the hot object; keep the origin partition out of the per-request path.

**Q: How do you detect hot partitions?** A: Per-partition request/throttle/size metrics and top-key sampling; alert on max-to-mean ratios.

**Q: Shard-key design rules to avoid this?** A: High cardinality, present in dominant queries, no monotonic/time-only component, and modelled against skewed — not uniform — access.

## Cheat sheet

- System throughput = hottest partition's capacity; averages lie.
- Read-hot → cache/replicate; write-hot → salt, sub-shard, or async-aggregate.
- Avoid time-only/low-cardinality shard keys; composite high-cardinality keys spread load.
- Instrument per-partition load and top keys; automate hot-key handling.

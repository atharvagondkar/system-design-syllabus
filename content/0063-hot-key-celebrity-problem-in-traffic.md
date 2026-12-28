---
title: Hot key / celebrity problem in traffic
group: 3 · Load balancing & traffic
order: 63
---

# Hot key / celebrity problem in traffic

## Definition

The hot key or celebrity problem is extreme popularity skew: a tiny fraction of keys — a celebrity's profile, a viral post, a flash-sale product — receives orders of magnitude more traffic than the median key, overwhelming whichever single shard, cache node, or database partition owns that key while the rest of the fleet idles. It is a load-balancing failure caused by data popularity, not total volume, and it recurs at every layer: traffic routing, caches, databases, and queues.

## Intuition

One checkout lane has a celebrity signing autographs while twenty lanes sit empty; adding more lanes does not help because everyone queues for the same person. Sharding by key normally spreads load, but a single key cannot be spread by hashing — it lands on exactly one node by design. The fixes all break that singularity somehow: replicate the hot key widely, split it into sub-keys, serve it from layers closer to users, or stop needing the key on every request.

## Diagram

```text
Normal keys: spread across cache nodes/partitions evenly
Celebrity key: 500k reads/s --> one node/partition --> saturation
Fixes: local cache per instance, CDN, replicate key with suffixes,
       request coalescing, split counter into shards and sum.
```

## How it works / Formal theory

Detection comes first: per-key request metrics, cache node CPU/throughput skew, partition-level throughput alarms (DynamoDB contributor insights, Redis hot-key sampling via --hotkeys or MONITOR sampling). A single Redis node sustains on the order of 100k simple ops/s in favourable benchmarks (hardware, value size and command mix move this a lot); a celebrity key at 500k reads/s saturates its node and adds queueing latency to every other key sharing it. Writes are worse: a hot counter or a celebrity's follower list updated by millions cannot be replicated read-only style and needs write splitting or asynchronous aggregation.

Read-side mitigations, in escalating order: cache the hot object at CDN/edge and in-process local caches with short TTLs so most reads never reach the shared tier; replicate the key to many cache nodes under suffixed keys (key#1..key#N) and read a random replica, spreading load N ways; request coalescing for miss storms; and precomputation/fan-out-on-write for feeds so reads are cheap lookups. Write-side: split counters into shards summed on read, batch/aggregate updates (count likes in streams, flush periodically), queue writes for serialised processing, or use CRDT counters that merge without coordination. Admission control per key protects neighbours when all else fails.

Design-time prevention: choose partition keys with high cardinality and even popularity where possible, avoid monotonic or celebrity-prone keys (single global counter row, one partition per celebrity), and set per-partition throughput alarms rather than fleet averages. Adaptive systems (DynamoDB adaptive capacity, Cassandra load balancing) rebalance some skew automatically, but a single key's ceiling is architectural, not operational.

```text
hot_key_load >> node_capacity while fleet average is low (skew, not volume)
replica spreading: per-node load ≈ hot_key_rate / N replicas
write splitting: counter shards S, read = sum(S), write contention / S
```

```text
Celebrity key ─▶ one cache shard (saturated) vs fleet idle
Fix: edge + local cache ─▶ key#1..key#20 replicas, random read ─▶ load / 20
```

## Worked example

Hypothetical: a social app's celebrity profile is read 800,000 times/s during a live event, against a Redis cluster where each node handles about 120,000 ops/s. The owning node saturates, its p99 latency rises from 1 ms to 80 ms, and unrelated keys on that node time out — a partial outage caused by one key at under 5% of fleet-average load. Mitigation in layers: CDN caches the public profile JSON for 5 s (absorbing ~95% of reads), app instances keep a 1 s in-process copy, and the Redis key is replicated to 16 suffixed copies with random selection for the remainder. Redis load for the key falls below 5,000 ops/s per node. The follower-count write path is separated: increments go to a stream and are aggregated every second, so the hot row is written once per second instead of thousands of times.

## Comparisons & trade-offs

| Mitigation | Layer | Load reduction | Cost/risk |
|---|---|---|---|
| CDN/edge caching | Traffic | 90%+ for public objects | Staleness seconds; purge needs |
| In-process local cache | App | Per-instance absorption | Coherence across instances |
| Key replication with suffixes | Cache | Linear in replica count | Update fan-out, stale replicas |
| Request coalescing | Cache/origin | Miss storms to ~1 | Waiter latency management |
| Write splitting/aggregation | Database | Contention divided/batched | Read-time summation, delay |
| Per-key admission control | All | Protects neighbours | Hot key itself degraded |

## Failure modes & traps

- Monitoring fleet-average utilisation while one shard melts; skew is invisible in averages.
- Scaling the cluster horizontally for a hot key that hashing pins to one node regardless of fleet size.
- Replicating a hot key for reads but forgetting update propagation, serving stale celebrity data indefinitely.
- A single global counter row/partition for likes or inventory that serialises all writes.
- Local caching without TTL discipline, so different instances serve wildly different versions during an event.

## Interview follow-ups

**Q: How do you detect hot keys in production?**

Per-key sampling metrics, shard-level throughput/CPU skew alarms, and cache tooling (Redis --hotkeys, keyspace notifications sampled). Alert on max/mean shard load ratio, not just averages.

**Q: Read-hot vs write-hot — different fixes?**

Read-hot: replicate and cache closer to users. Write-hot: split, batch, aggregate asynchronously, or use mergeable structures (CRDT counters). Replication does not fix write contention.

**Q: How many replicas for a hot key?**

Enough that per-replica rate is comfortably below node capacity with headroom for spikes: replicas ≥ hot rate / safe per-node rate. Automate detection and replica creation for recurring celebrities.

**Q: Can consistent hashing solve celebrity keys?**

No — hashing assigns one key to one node deterministically. Bounded-load variants spill some traffic but break affinity; explicit replication/splitting is the real fix.

**Q: What about hot partitions in queues/streams?**

A celebrity partition key serialises consumer throughput. Split the key with salting where ordering allows, or accept per-key ordering only where the product truly needs it.

## Deep dive — derivations, edge cases and decision rules

Popularity skew is usually modelled with a Zipf law: the key of rank $k$ receives share proportional to $k^{-s}$ for exponent $s$ near $1$ in many social and catalogue workloads. The operational consequence is a ceiling argument. If one node sustains $\mu_{node}$ operations per second and the hottest key attracts rate $r_{hot}$, then no cluster size fixes saturation when $r_{hot} > \mu_{node}$, because hashing assigns that key to one node; adding nodes only lowers average utilisation while the hot node stays pinned. Replication with $N$ suffixed copies and uniform random selection gives per-copy rate $r_{hot}/N$ in expectation, but the maximum copy load exceeds the mean: with random routing, the busiest of $N$ copies runs perhaps $10$--$30\%$ above average at large counts, so size $N$ against the maximum, not the mean. For writes, a single counter serialises at roughly $1/L_{update}$ updates per second per row under locking; splitting into $S$ shards raises that ceiling toward $S/L_{update}$ while making reads pay an $S$-way sum, so shard count trades write ceiling against read cost explicitly.

$$
N \;\ge\; \frac{r_{hot}}{\mu_{safe}}, \qquad \text{write ceiling} \approx \frac{S}{L_{update}}, \qquad \text{read cost} = O(S)
$$

Hypothetical sensitivity example, different from the celebrity profile above: a flash-sale inventory key for one sneaker drop receives $r_{hot} = 240{,}000$ reads/s and $9{,}000$ reservation attempts/s. A cache node safely sustains $\mu_{safe} = 60{,}000$ reads/s at target latency, so $N \ge 4$ copies is the arithmetic minimum; provisioning $N = 8$ leaves headroom for a $1.5\times$ traffic surprise and for max-copy imbalance. But reads are not the binding constraint: reservations must decrement stock atomically, and a single row with $2$ ms lock hold time caps at about $500$ decrements/s, eighteen times below demand. Splitting stock into $S = 50$ buckets of equal inventory raises the ceiling to roughly $25{,}000$/s, yet introduces false sold-outs when some buckets empty while others hold stock, requiring bucket rebalancing or a fallback scan. Sensitivity: if demand is only $3{,}000$/s, $S = 10$ suffices and read-side summation stays cheap; if the sale is global and buckets are regional, cross-region transfers add latency and oversell risk that no shard count removes.

Edge cases: hot keys move. A key that is cold at design time becomes hot during an incident, a news event, or an attack, so static replica lists decay; detection must be continuous and mitigation automatic enough to act within minutes. Replication creates an update fan-out obligation: every write must reach $N$ copies or copies must expire quickly, otherwise different readers see different values and the inconsistency is user-visible precisely because the key is popular. Local in-process caching multiplies staleness by instance count during rapid change, for example a price correction visible on some instances for the full local TTL. Salting a stream partition key destroys per-key ordering and can break consumers that assumed it. Finally, per-key rate limiting protects neighbours but deliberately degrades the most-wanted content, which may be the worst product outcome during the event that made it hot.

Decision rules: alarm when max shard throughput exceeds $3\times$ the median shard for $5$ minutes, or when any single key exceeds $20\%$ of one node's safe capacity. Provision replicas as $N \ge r_{hot} / (0.5\,\mu_{node})$ so a replica loss or traffic doubling still fits. Keep local-cache TTL for hot mutable objects at $1$ s or less unless staleness is explicitly accepted, and propagate updates to all suffixed copies with the same write or a sub-second expiry. Split write-hot counters when sustained update rate exceeds $30\%$ of the single-row ceiling $1/L_{update}$. Pre-warm replicas and CDN rules for scheduled events at $2\times$ forecast peak, and rehearse the un-scheduled case with an automated hot-key runbook.

### Sources

- [Redis documentation](https://redis.io/docs/latest/)
- [Amazon DynamoDB developer guide](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/Introduction.html)

## Cheat sheet

- Skew, not volume: one key saturates its node while fleet idles.
- Reads: edge + local cache + suffixed key replicas with random pick.
- Writes: split counters, aggregate asynchronously, CRDTs.
- Monitor max/mean shard load and per-key rates; averages hide hot keys.
- Partition-key choice at design time prevents most celebrity partitions.

---
title: In-memory databases and durability trade-offs
group: 5 · Databases
order: 109
---
# In-memory databases and durability trade-offs

> 5.3 Database types & specialised stores · Priority P2
## Definition

An in-memory database keeps its primary dataset in RAM, using disk (if at all) for durability via snapshots and logs rather than as the working store. Redis, Memcached (cache-grade), SAP HANA, VoltDB, and in-memory modes of general databases span the category. Removing disk from the read/write path cuts latency to microseconds and raises throughput dramatically, at the cost of capacity bounded by RAM economics and durability that must be engineered explicitly: whatever is only in memory vanishes on crash or power loss.

## Intuition

Disk is a warehouse across town; RAM is the desk in front of you. Working from the desk is a hundred times faster, but the desk is small and expensive per square metre, and if the building burns down, desk contents are gone unless you photographed them (snapshots) or kept a diary of every change (write-ahead log/AOF) stored elsewhere. In-memory design is deciding which data deserves desk space, how often to photograph the desk, and how much loss since the last photograph the business tolerates.

## Diagram

```text
Dataset in RAM --> microsecond access, high throughput per node
Durability: snapshots + append log + replicas (disk not in read path)
Cost: RAM $/GB >> SSD >> object storage; dataset must fit, with replicas
Tier: hot in RAM, warm on SSD, cold in object storage.
```

## How it works

**Why RAM is fast.** No seek/rotation, no page-cache misses, data structures designed for pointers rather than pages (hash tables, skiplists, trees without fanout constraints). Latencies: RAM access ~100 ns, in-memory DB operation ~1–10 µs locally, versus SSD random read ~50–100 µs and disk milliseconds. Note network RTT often dominates: a remote in-memory store at 0.5 ms RTT versus local SSD can narrow the gap — co-location and pipelining matter.

**Durability mechanisms.** Snapshotting (Redis RDB): periodic fork-and-dump of memory to disk; recovery loads the snapshot, losing writes since. Append-only log (Redis AOF): every write logged, fsync policy trades loss window (everysec ≈ ≤1s loss; always ≈ durable, slower). Replication to other nodes (in-memory replicas, possibly with disk) protects against node loss. Serious in-memory systems combine log + snapshot + replication; cache-grade systems use none and treat loss as a cold cache.

```
loss window by mechanism:
  snapshot every 5 min only        -> up to 5 min of writes lost
  AOF fsync everysec               -> up to ~1s lost
  AOF fsync always + sync replica  -> ~no acked-write loss, highest latency
recovery time ≈ snapshot load + log replay (size / disk bandwidth)
```

**Capacity economics.** RAM costs roughly an order of magnitude more per GB than SSD and far more than object storage. A 1 TB dataset in RAM means a fleet of large-memory nodes with replication multiplying cost; the same on SSD is unremarkable. Compression, tiering (hot in RAM, warm on SSD/flash in products that support it), and data-structure efficiency (avoid per-key overhead blowups) decide feasibility. Memory fragmentation and allocator overhead mean provisioning 1.5–2x raw data size is common.

**When speed justifies it.** Session stores, real-time leaderboards/counters, rate limiting, trading/matching, feature stores for ML inference, caching layers, and OLTP working sets that fit RAM with extreme latency needs. When the working set fits page cache anyway, a disk-based DB already serves from RAM — the in-memory advantage then is data-structure and no-buffer-management overhead, smaller than marketing suggests.

**Failure behaviour.** Node loss = data loss for its shard unless replicated; restart = reload time proportional to dataset (minutes for large snapshots) during which the node serves nothing or partial data. Memory pressure is a hard wall: eviction (cache mode) or write rejection/OOM (database mode). Plan headroom and eviction policy as first-class design, not afterthoughts.

## Worked example (hypothetical)

Hypothetical: a gaming leaderboard, 50 million players, scores updating 20,000/sec, top-100 queries 5,000/sec, p99 budget 10 ms. Redis sorted set: one key, 50M members — memory roughly 50M x (member + score + overhead ~100+ bytes) ≈ 5+ GB, feasible on one large node but a single hot key/shard; shard by region/league if needed. `ZINCRBY` per score update and `ZREVRANGE 0 99` per query are microseconds of server time. Durability: AOF everysec plus a replica; losing ≤1s of score updates on failover is acceptable for a leaderboard, stated explicitly. Contrast storing in Postgres with an index on score: top-100 query is an index scan, updates are row writes with WAL — actually viable, but 20,000 updates/sec on indexed score column causes index churn; Redis wins on simplicity at this shape. If scores determined prize payouts, durability requirements would harden: synchronous replication, fsync-always, or Postgres as system of record with Redis as derived view.

## Comparisons & trade-offs

| Dimension | In-memory DB | Disk DB (SSD, cached) | Cache (Memcached) |
|---|---|---|---|
| Latency | µs–sub-ms | Sub-ms when cached | Sub-ms |
| Capacity cost/GB | Highest (RAM) | Moderate | Highest, disposable |
| Durability | Snapshot/log/replica, engineered | WAL, strong by default | None |
| Data structures | Rich (sorted sets, etc.) | Tables/indexes | Blobs |
| Recovery | Reload snapshot + replay | WAL replay | Cold, refill |
| Best fit | Sessions, counters, real-time | System of record | Disposable read cache |

## Failure modes & traps

- **Loss window unexamined:** snapshot-only durability silently accepting minutes of write loss.
- **Memory wall:** dataset growth hits RAM ceiling; eviction or OOM in production instead of planned sharding/tiering.
- **Restart reload time** for large datasets causing extended unavailability after failover.
- **Per-key overhead surprise:** small values with large metadata overhead multiplying memory 3–5x.
- **Single-node hot key** (one sorted set/counter) capping throughput despite fleet size.
- **Paying RAM prices for cold data** that SSD/object tiers would serve fine.

## Interview follow-ups

**Q: How do in-memory databases handle durability?** A: Snapshots plus append-only logs plus replication, with fsync policy setting the loss window; state the tolerated loss explicitly per use case.

**Q: When is in-memory not worth it?** A: Dataset large relative to RAM budget, working set already cached by a disk DB, or durability/query needs pointing to a relational system of record.

**Q: Recovery time concerns?** A: Reloading snapshots and replaying logs scales with dataset size; replicas and incremental snapshots bound the unavailable window.

**Q: Capacity planning?** A: Raw data plus per-key overhead, fragmentation, replication factor, and headroom — commonly 1.5–2x raw size per copy.

**Q: In-memory DB vs cache?** A: Cache data is disposable and refillable; in-memory DB data is authoritative with engineered durability — confusing the two loses data.

## Deep dive — derivations, edge cases and decision rules

### Mechanism: latency budget and the durability–throughput frontier

End-to-end latency for a remote in-memory operation decomposes as network RTT plus server execution; on a LAN the RTT is roughly 0.2–0.5 ms while server time for a simple command is 1–10 µs, so the network, not RAM, sets the floor — pipelining $P$ commands per round trip raises throughput toward $P/\text{RTT}$ operations per connection and is worth more than any data-structure micro-optimisation. Durability choices trace a frontier: fsync-per-write bounds loss to zero acknowledged writes but caps throughput near the storage device's fsync rate (hundreds to thousands/sec on many SSDs, worse on network volumes); group commit with a window $t$ amortises one fsync over all writes in that window, trading up to $t$ seconds of loss for near-memory throughput. Synchronous replication moves the same trade to the network: acknowledging only after a replica confirms adds one RTT but survives node loss without disk. Expected data loss is loss-window $\times$ write rate, which converts an abstract policy into countable lost operations.

$$
\text{latency}\approx \text{RTT}+t_{\text{exec}},\qquad E[\text{lost writes}]\approx \text{write rate}\times\text{loss window}
$$

### Second worked example (hypothetical): feature-store sensitivity

Hypothetical: an ML feature store serves 300 million user feature vectors of 200 bytes for online inference at 80,000 reads/sec and 5,000 updates/sec, p99 budget 5 ms. Payload is 60 GB; with per-key overhead and fragmentation at $1.6\times$, one copy needs about 96 GB RAM, and a replica doubles that to roughly 192 GB — a handful of large-memory nodes, sharded by user hash. Sensitivity to durability: features are recomputable from the offline store within an hour, so snapshot-plus-replica with a 5-minute loss window risks $5{,}000\times300=1.5$ million stale feature updates after a double failure, degrading model quality slightly rather than corrupting anything; fsync-always would buy nothing the business values. Sensitivity to value size is sharper: expanding vectors to 2 KB (richer features) pushes one copy toward 700+ GB and read egress to $80{,}000\times2\text{KB}=160$ MB/sec per shard set, at which point tiering cold users to SSD or quantising features to int8 (4$\times$ smaller) beats buying RAM. Sensitivity to locality: co-locating the store in the inference region keeps RTT near 0.3 ms; serving cross-region adds 60+ ms and blows the 5 ms budget regardless of RAM speed.

### Edge cases and failure analysis

Fork-based snapshots copy page tables and trigger copy-on-write on every page modified during the dump; under heavy writes this can double memory pressure and stall or OOM the node precisely when it is busiest. Replication lag under write bursts means failover promotes a replica missing seconds of writes even with AOF enabled on the primary — durability is set by the replica's state, not the primary's disk. Memory fragmentation after churn can strand 30–50% of RAM unusable for large allocations while reporting plenty free. Eviction under `maxmemory` silently converts a database into a lossy cache; if the dataset is authoritative, eviction must alarm, not absorb. Restart reload of a 100 GB snapshot from object storage at 500 MB/sec takes over three minutes before log replay even starts, during which the shard is unavailable unless a replica serves.

### Decision rules and thresholds

Pay for RAM only for data whose access rate or latency budget SSD cannot meet; if p99 budget exceeds ~5–10 ms and the working set fits page cache, a disk database is usually cheaper per GB by an order of magnitude. Provision memory at $1.5$–$2\times$ payload per copy and alert at 70% utilisation, before eviction or fork pressure bites. Choose loss window from business cost: recomputable data tolerates minutes, money-moving data needs synchronous replication or a durable system of record behind the in-memory layer. Pipeline or batch client requests whenever RTT exceeds server time by $10\times$ or more. Keep in-memory shards small enough that snapshot reload plus replay fits the failover budget, typically under a few minutes.

### Sources

- [Redis documentation](https://redis.io/docs/latest/)
- [Memcached](https://memcached.org/)

## Cheat sheet

- RAM latency µs, capacity expensive; durability is engineered, not default.
- Snapshot + AOF + replication; fsync policy = loss window.
- Watch per-key overhead, memory wall, reload time, hot keys.
- Authoritative vs disposable data decides how much durability to buy.

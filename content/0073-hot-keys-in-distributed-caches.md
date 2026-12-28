---
title: Hot keys in distributed caches
group: 4 · Caching
order: 73
---

# Hot keys in distributed caches

## Definition

Hot keys in distributed caches are individual keys whose request rate exceeds what the single node owning them can serve, because hash-based placement pins each key to one node (plus replicas for failover, not usually for read scaling). The node saturates on CPU or network while peers idle, latency rises for all keys sharing that node, and adding cluster nodes does not help because the hot key does not move. It is the celebrity problem expressed inside Redis/Memcached clusters specifically.

## Intuition

A single supermarket till with a queue around the block while other tills are closed — except the queue formed because everyone needs the one item only that till sells. Distributed caches shard by key for capacity, but popularity is not uniform, so the hottest key sets a hard ceiling. The remedies replicate or relocate that item: copies at many tills, a copy in every shopper's pocket (local cache), or pre-packaged bundles that avoid the till entirely.

## Diagram

```text
Key hash --> one Redis node/slot owns hot key
  400k reads/s x 8 KB --> node CPU + network saturate, p99 explodes
Fixes: in-process cache (seconds TTL) per app instance,
       replicate key (k#1..k#N), CDN for public values, split value.
```

## How it works / Formal theory

Redis specifics: a single-threaded command execution model (with I/O threading in modern versions) means one hot key's operations serialise on one core; a node may sustain on the order of 100k simple ops/s in favourable benchmarks (hardware/value/command dependent), but large values shift the bottleneck to network bandwidth — a 100 KB value read 20,000 times/s is 2 GB/s from one node. Cluster mode adds MOVED/ASK redirection overhead if clients cache slot maps poorly. Detection: redis-cli --hotkeys (LFU-based sampling), --bigkeys for size, keyspace hit/miss and per-node CPU skew, and application-level per-key rate sampling for top keys. Memcached has analogous single-node pinning, mitigated by client-side replication features in some libraries (e.g., mcrouter pools).

Mitigations ranked by leverage: local in-process caching of the hot value with 0.5–5 s TTL (absorbs most reads per instance); CDN/edge caching if the value is public HTTP content; key replication with suffixes (hotkey#0..#N) and random read selection, with writes updating all copies or accepting TTL convergence; read replicas with client-side load balancing where the deployment supports it (Redis Cluster replicas can serve reads with READONLY); splitting the value (shard a large hash/list across keys) when size or partial updates are the issue; and request coalescing for miss/refresh moments. Write-hot keys need different treatment: split counters, batch updates, or move the workload to a stream/aggregation design.

Prevention in key design: avoid single keys for global state (global counters, one leaderboard sorted set for the whole platform may be fine until it is not), namespace by tenant/user where popularity naturally spreads, and set alerts on per-node load skew (max/mean ratio) rather than cluster averages. Automatic hot-key detection and replication exists in some managed services and proxies; building it yourself requires care with write propagation and replica staleness.

```text
node_ceiling ≈ 100-200k simple ops/s, or NIC bandwidth / value_size for large values
replication spreading: per-node rate = hot_rate / N copies
local cache absorption: shared-tier rate = total_rate x (1 - local_hit_ratio)
```

```text
hotkey ─▶ node 7 (CPU 100%, queueing)   nodes 1-6,8-12 idle
Fix: local cache (1s TTL) + hotkey#0..15 replicas, random read
```

## Worked example

Hypothetical: a live-sports app stores match state in one Redis key read 400,000 times/s during a final, value size 8 KB. The owning node saturates network at roughly 3.2 GB/s demand and CPU queueing pushes p99 to 60 ms; other keys on the node (sessions) time out. Adding cluster nodes changes nothing. The fix layers: app instances cache match state locally for 500 ms (each instance serves its share, shared-tier reads drop ~98%), the Redis key is replicated to 8 suffixed copies updated by the writer every second, and clients pick a random copy. Per-node load for the key falls below 2,000 ops/s. Session keys are also moved to a separate cluster so future hot keys cannot hurt authentication — bulkheading at cluster level.

## Comparisons & trade-offs

| Mitigation | Load reduction | Staleness | Complexity | Notes |
|---|---|---|---|---|
| Local in-process cache | 90–99% | Local TTL (0.5–5 s) | Low | First resort for read-hot keys |
| CDN/edge | 90%+ if public | Edge TTL | Low | Only for HTTP-servable values |
| Suffixed key replicas | Linear in copies | Write propagation/TTL | Medium | Random read selection |
| Replica reads (READONLY) | Linear in replicas | Replication lag | Medium | Redis Cluster support varies by client |
| Value splitting | By shard count | Per-shard | Medium | Large hashes/lists/counters |
| Separate clusters by criticality | Isolation, not reduction | None | Medium | Protects neighbours (bulkhead) |

## Failure modes & traps

- Scaling the cluster out and expecting the hot key to spread; hashing keeps it pinned.
- Large hot values saturating node network while CPU looks fine; check bytes, not just ops.
- Replicating for reads but updating only the primary copy, serving stale replicas indefinitely.
- Hot key sharing a node/cluster with sessions or locks, so its saturation breaks unrelated critical paths.
- No per-key or skew monitoring; cluster-average CPU hides the saturated node.

## Interview follow-ups

**Q: How do you find hot keys in Redis Cluster?**

--hotkeys sampling (needs LFU policy), per-node CPU/ops skew, bigkeys for size, and app-level top-key counters. Correlate with latency by node.

**Q: Local cache or key replication first?**

Local cache: simplest, biggest absorption, bounded staleness by TTL. Replication when local caching is impossible (many small clients) or staleness tolerance is near zero.

**Q: What about write-hot keys in Redis?**

Split counters across suffixed keys summed on read, batch increments client-side, or aggregate via streams. Replication does not help write contention on one key.

**Q: Do Redis Cluster replicas solve hot reads?**

They can with READONLY replica reads if clients support it, bounded by replica count and replication lag. Many clients do not, hence suffix replication remains common.

**Q: How do proxies help?**

Smart proxies (mcrouter, Redis proxies with hot-key replication) can detect and replicate hot keys transparently, at the cost of another tier to operate.

## Deep dive — derivations, edge cases and decision rules

A hot key is bounded by whichever resource its owning node exhausts first, and the two candidate ceilings scale differently. The operations ceiling is roughly constant per node — a single-threaded executor completes a bounded number of simple commands per second, call it $C_{ops}$ — while the bandwidth ceiling falls inversely with value size $s$: $C_{bw} = B/s$ for node network bandwidth $B$. The sustainable rate for the key is $\min(C_{ops}, B/s)$ minus whatever neighbouring keys on the same node consume, which is why a hot key is also a noisy-neighbour problem. Queueing makes the approach to the ceiling nonlinear: with utilisation $\rho$ of the bottleneck, mean latency inflates by about $1/(1-\rho)$, so running the owning node at 90% of its ceiling already multiplies queueing delay tenfold, and p99 degrades well before throughput saturates. Replication by suffixing divides the rate: with $N$ copies and uniform random selection, per-node load is $\lambda/N$, but the hottest copy under imperfect randomness follows a balls-into-bins maximum that exceeds the mean, so $N$ should be sized for the max, not the average.

$$\lambda_{max} \approx \min\left(C_{ops}, \frac{B}{s}\right)(1-\rho_{neighbours}), \qquad \text{latency inflation} \approx \frac{1}{1-\rho}$$

Hypothetical second example: a flash-sale inventory counter is read 260,000 times/s as a small 200-byte value, so bandwidth is irrelevant and the node's operations ceiling, assumed 150,000 simple ops/s with neighbours taking 30,000, leaves 120,000 — less than half the demand, and queueing delay explodes. Sensitivity: local caching with a 1 s TTL across 80 instances absorbs nearly all reads if each instance sees the key many times per second, cutting shared-tier load to at most about 80 refreshes/s plus misses. Suffix replication alone would need at least $\lceil 260{,}000/120{,}000 \rceil = 3$ copies at the mean, but 5–6 to keep the hottest copy below 70% utilisation. If instead the value were a 50 KB product bundle read 30,000 times/s, demand is 1.5 GB/s and bandwidth binds first; suffixing still helps linearly, but compressing the bundle or serving it from a CDN attacks $s$ directly and may beat replication.

Edge cases punish naive replication. Writes must update every copy or copies diverge until TTL; a writer that updates copies sequentially leaves a window where readers see different generations, unacceptable for counters that must be monotonic. Hash tags can accidentally re-concentrate suffixed copies if the tag portion is identical — the suffix must sit inside the hashed portion or copies land in one slot. Client-side random selection with a weak or seeded-per-process random source can skew load onto one copy per instance cohort. Read replicas help only if clients actually issue replica reads and tolerate replication lag; during failover the replica set shrinks exactly when load is highest. Finally, detecting hot keys by sampling misses short-lived spikes: a key hot for ninety seconds during a sale may never appear in hourly reports, so detection needs per-second top-key sketches at the application or proxy layer.

Decision rules: alert on node skew, max-to-mean CPU or ops ratio above about 1.5 sustained for a minute, rather than cluster averages. Keep any single key below roughly 25% of a node's operations or bandwidth ceiling; above that, add local caching first if 0.5–5 s staleness is tolerable, since it gives the largest reduction per unit of complexity. Choose suffix count $N$ so that $\lambda/N$ stays under 50–70% of the per-node ceiling after neighbour load. For write-hot keys, replication is the wrong tool: shard the counter and sum on read, or batch increments, when writes exceed about 10% of the node's ceiling. Isolate latency-critical small keys such as sessions onto a separate cluster whenever a plausible hot key could share their node.

### Sources

- [Redis documentation](https://redis.io/docs/latest/)
- [Memcached](https://memcached.org/)

## Cheat sheet

- One key = one node ceiling (~100–200k ops/s or NIC/value size).
- Local cache first, then suffixed replicas with random reads.
- Write-hot keys need splitting/batching, not replication.
- Monitor node skew (max/mean) and per-key rates, not averages.
- Separate clusters by criticality to bulkhead neighbours.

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

## Cheat sheet

- One key = one node ceiling (~100–200k ops/s or NIC/value size).
- Local cache first, then suffixed replicas with random reads.
- Write-hot keys need splitting/batching, not replication.
- Monitor node skew (max/mean) and per-key rates, not averages.
- Separate clusters by criticality to bulkhead neighbours.

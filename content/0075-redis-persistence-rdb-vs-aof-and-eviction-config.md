---
title: Redis persistence: RDB vs AOF and eviction config
group: 4 · Caching
order: 75
---

# Redis persistence: RDB vs AOF and eviction config

## Definition

Redis persistence determines what survives a restart. RDB snapshots fork the process and write a compact point-in-time dump of the dataset, at configured intervals or on demand. AOF (append-only file) logs every write command, replayed on restart, with fsync policies trading durability against performance; modern Redis uses multi-part AOF with a base RDB plus incremental AOF. Eviction configuration (maxmemory and policy) decides what happens when memory fills: evict by LRU/LFU/TTL/random among all keys or only volatile keys, or reject writes with noeviction.

## Intuition

RDB is a photograph taken every few minutes: compact and fast to restore, but everything since the last photo is lost if the camera breaks. AOF is a diary of every change: replaying it reconstructs the present almost exactly, but the diary grows and replay takes longer. Running both — photo plus diary since the photo — is the modern default. Eviction policy is the separate question of what to throw away when the desk is full, and it must match whether Redis is a cache (throw away freely) or a store (throw away nothing, error instead).

## Diagram

```text
Redis memory --RDB snapshot (fork, periodic)--> dump.rdb
             --AOF append every write--------> appendonly.aof
Restart: load RDB (fast, loses since snapshot) and/or replay AOF
appendfsync everysec (default): lose at most ~1s; always: slower, safer
```

## How it works / Formal theory

RDB mechanics: BGSAVE forks; the child writes the dataset copy-on-write while the parent serves traffic. Fork cost scales with memory size and page-table copying — a 50 GB instance can pause noticeably at fork and memory usage spikes as writes dirty pages during snapshot. Snapshot frequency (save 900 1, save 300 10, save 60 10000 style rules) bounds data loss to the interval. Restore is fast (binary load). RDB files suit backups, cloning, and disaster recovery copies shipped to object storage.

AOF mechanics: writes append to the AOF buffer, flushed per appendfsync policy: always (fsync per write, safest, slowest — throughput bounded by disk fsync rate), everysec (default; about a second of writes at risk in normal operation, minimal performance cost), no (OS decides; loss window can be tens of seconds). AOF rewrite compacts the log into a minimal command sequence (multi-part AOF: base RDB + incremental files), forked similarly to RDB. Combined persistence (RDB base + AOF increments) gives fast restarts and small loss windows and is the recommended production setup when Redis holds data that matters. Replication adds availability but replicas can lose acknowledged writes on failover without WAIT-based synchronous acknowledgement — persistence and replication solve different problems.

Eviction configuration: maxmemory sets the cap (leave headroom for fork copy-on-write and fragmentation; setting maxmemory to 100% of RAM invites OOM during BGSAVE). Policies: allkeys-lru/lfu/random (cache behaviour), volatile-lru/lfu/ttl/random (only keys with TTLs evictable — dangerous if most keys lack TTLs, effectively noeviction), noeviction (writes error when full — correct for store-like use, where silent eviction is data loss). LFU policies need lfu-decay-time tuning; approximated LRU/LFU sampling (maxmemory-samples) trades accuracy for CPU. Fragmentation ratio monitoring and activedefrag matter for long-lived instances with churn.

```text
RDB loss window = snapshot interval; AOF loss window = fsync policy (always~0, everysec~1s)
fork memory spike ∝ write rate x snapshot duration (copy-on-write dirty pages)
maxmemory < RAM - headroom for fork + fragmentation
```

```text
Writes ─▶ AOF append (fsync everysec) + periodic RDB snapshot ─▶ restart: load base + replay AOF
Memory full ─▶ eviction policy: allkeys-lfu (cache) vs noeviction (store)
```

## Worked example

Hypothetical: a session store holds 20 GB in Redis; losing sessions logs users out, so durability matters but 1 s of loss is acceptable. Configuration: AOF everysec plus RDB snapshots every 15 minutes, maxmemory 24 GB on a 32 GB host leaving fork headroom, noeviction policy so memory pressure errors writes visibly instead of silently evicting sessions, with alerts at 75% memory. Restart recovery loads the RDB base and replays minutes of AOF in about 40 s. Contrast a pure cache deployment of the same size: persistence disabled or RDB-only for warm restart, allkeys-lfu eviction, maxmemory near RAM limit — losing everything on restart is a performance event, not data loss, provided origin protection exists.

## Comparisons & trade-offs

| Setting | Options | Durability | Performance cost | Fits |
|---|---|---|---|---|
| RDB snapshots | save rules / BGSAVE | Loss = interval | Fork spikes | Backups, warm restart |
| AOF always | fsync per write | ~Zero loss | High, disk-bound | Small critical datasets |
| AOF everysec | fsync 1/s | ~1 s loss | Low | Default for store-like use |
| RDB+AOF combined | Base + increments | ~1 s loss, fast restart | Moderate | Production default |
| No persistence | — | Total loss on restart | None | Pure cache with origin protection |
| Eviction: allkeys-lfu/lru | Evict any key | Cache semantics | Sampling CPU | Cache deployments |
| Eviction: noeviction | Error writes | Store semantics | None | Sessions, queues, counters |

## Failure modes & traps

- Store-like data (sessions, queues) on allkeys-lru, silently evicting live data under memory pressure.
- maxmemory set to full RAM, so BGSAVE fork copy-on-write OOMs the instance it was protecting.
- Volatile-* eviction when few keys have TTLs, behaving as noeviction while operators believe eviction is on.
- AOF everysec assumed zero-loss in design docs; the 1 s window must be acceptable to the product.
- Persistence enabled but never tested: restore drills are the only proof backups work.

## Interview follow-ups

**Q: RDB, AOF, or both for production?**

Both (multi-part AOF with RDB base) when data matters: fast restart plus ~1 s loss window. RDB-only or none for pure caches where loss is a performance event.

**Q: How much memory headroom for fork?**

Depends on write rate during snapshot; leave 25–50% headroom on write-heavy instances or use replicas for snapshots/backups to move fork cost off the primary.

**Q: Which eviction policy for a cache?**

allkeys-lfu for skewed popularity, allkeys-lru as the general default. Volatile policies only when TTL discipline is guaranteed.

**Q: Does replication replace persistence?**

No: replication gives availability, persistence gives restart durability and backups. Failover can still lose acknowledged writes without WAIT; design loss tolerance explicitly.

**Q: How do you test recovery?**

Restore drills from RDB/AOF into a scratch instance, timed, on a schedule. Untested persistence is a hypothesis.

## Deep dive — derivations, edge cases and decision rules

Persistence choices are governed by two independent quantities: the recovery point objective, how much acknowledged work may vanish, and the copy-on-write memory transient during fork. For RDB, expected loss on a crash is uniform over the snapshot interval $T$, so mean loss is $T/2$ and worst case $T$; halving the interval halves expected loss but doubles fork frequency. For AOF with `everysec`, loss is bounded by about one second of writes plus whatever the operating system buffered, while `always` bounds loss near zero but caps throughput at the disk's fsync rate — often only hundreds to a few thousand writes per second on cloud volumes without provisioned IOPS. The fork transient is the subtler derivation: after fork, each page the parent modifies is copied, so extra memory grows as write rate times snapshot duration times page granularity. A dataset of size $M$ snapshotted over $D$ seconds while writes dirty distinct pages at rate $w$ bytes/s needs up to $\min(M, wD)$ of additional RAM, which is why headroom must scale with write intensity, not just dataset size.

$$\text{extra RAM}_{fork} \approx \min(M,\ w \cdot D), \qquad E[\text{RDB loss}] = \frac{T}{2}, \qquad \text{throughput}_{AOF\ always} \le \text{fsync rate}$$

Hypothetical second example: a rate-limit and quota store holds 12 GB, takes 25,000 writes/s, and dirtying is spread across counters so roughly 40 MB of distinct pages change per second. An RDB snapshot taking 90 s to write could therefore demand up to $40 \times 90 = 3.6$ GB of copy-on-write headroom; setting `maxmemory` to 14 GB on a 16 GB host leaves only 2 GB and risks the OOM killer choosing the parent mid-snapshot. Sensitivity: if writes concentrate on a small hot set, dirty-page rate falls to perhaps 5 MB/s and the transient is only 450 MB, so the same configuration is safe — measuring dirty-page behaviour matters more than rules of thumb. On durability, losing one second means losing about 25,000 counter increments, which for rate limiting is harmless but for prepaid quota is a billing leak; that distinction, not the technology, decides between `everysec` and `always` or moving quotas to a database.

Edge cases arise where persistence and eviction interact. A `volatile-*` policy with few TTL-bearing keys behaves as `noeviction` while dashboards claim eviction is enabled. Eviction under `allkeys-lfu` during an AOF rewrite can discard keys the rewrite is about to serialise, which is legal for a cache but surprising for a store. Fork latency itself grows with page-table size, so very large instances see a latency spike at snapshot start even before copy-on-write costs; taking snapshots from a replica moves that spike off the primary but the replica must have equal headroom. AOF files on a full or slow disk stall writes when the fsync thread falls behind, converting a durability feature into an availability failure. Restoring is also a load event: a freshly restarted instance with a cold operating-system cache serves slowly while pages fault in, and clients stampeding it can look like a second outage.

Decision rules: classify the deployment first — if silent eviction of any key is data loss, use `noeviction`, alert at 70–75% of `maxmemory`, and treat memory as a capacity-planning input. Set `maxmemory` no higher than RAM minus measured fork transient minus fragmentation allowance, commonly leaving 25–50% headroom on write-heavy primaries. Choose `everysec` when one second of loss is product-acceptable, `always` only after benchmarking fsync throughput against peak write rate with margin, and RDB-only or none for pure caches with origin protection. Snapshot from replicas where possible. Finally, schedule restore drills that time full recovery, including client reconnection, at least quarterly; a backup that has never been restored should be assumed not to exist.

### Sources

- [Redis documentation](https://redis.io/docs/latest/)
- [Amazon ElastiCache](https://aws.amazon.com/elasticache/)

## Cheat sheet

- RDB = snapshots (loss = interval); AOF = write log (loss = fsync policy).
- Combined RDB+AOF everysec is the store-like production default.
- Fork copy-on-write needs memory headroom; maxmemory < RAM.
- Cache → allkeys-lfu/lru; store → noeviction. Volatile policies are a trap.
- Test restores; replication is availability, not durability.

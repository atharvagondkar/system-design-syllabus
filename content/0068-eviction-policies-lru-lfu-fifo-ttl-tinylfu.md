---
title: Eviction policies: LRU, LFU, FIFO, TTL, TinyLFU
group: 4 · Caching
order: 68
---

# Eviction policies: LRU, LFU, FIFO, TTL, TinyLFU

## Definition

Eviction policies decide which entries a full cache discards to make room for new ones. LRU evicts the least recently used; LFU evicts the least frequently used; FIFO evicts oldest inserted regardless of use; TTL expiry removes entries by age; TinyLFU and its Window-TinyLFU variant (used in Caffeine) approximate frequency with a compact sketch and admission control, achieving near-optimal hit ratios on skewed workloads. Policy choice matters because cache size is finite and working sets rarely fit entirely.

## Intuition

A small desk can hold only so many files. LRU keeps what you touched recently, betting you will touch it again soon — usually right. LFU keeps what you use most often overall, protecting perennial references but also hoarding files from last month's project. FIFO is a conveyor belt, indifferent to usefulness. Modern policies combine recency and frequency because real workloads have both: a hot set that persists and a shifting frontier of recent items.

## Diagram

```text
Cache full -> evict by policy:
  LRU: least recently used    LFU/TinyLFU: least frequently used
  FIFO: oldest inserted       TTL: expired first
Scan of cold keys flushes LRU; LFU protects proven hot entries.
Redis approximates LRU/LFU by sampling keys (default sample 5).
```

## How it works / Formal theory

Workload shape decides. Under Zipf-like popularity (a few hot keys, long tail), LFU-family policies protect hot entries from being flushed by one-hit wonders — a scan of many cold keys evicts the entire LRU cache (scan resistance problem), while TinyLFU admission rejects most scan entries because their estimated frequency is below incumbents'. Under shifting working sets (time-of-day patterns), pure LFU suffers cache pollution by formerly-hot entries; aging/decay of frequency counts (as in LFU with periodic halving, or W-TinyLFU's window) fixes this. LRU remains strong for recency-correlated workloads and is simple; segmented LRU and CLOCK approximations (used by operating systems and Redis's approximated LRU with sampled eviction) trade exactness for O(1) operation.

Implementation realities: exact LRU needs a linked list updated on every access — contention under concurrency — so production systems approximate: Redis samples N random keys and evicts the idlest (maxmemory-samples, default 5), approaching true LRU quality as samples rise; Caffeine's W-TinyLFU uses a small recency window plus frequency sketch with admission filtering. Memory overhead per entry (key, value, TTL, metadata — often 50–100+ bytes in Redis) means eviction policy interacts with entry size: many tiny entries versus few large ones may warrant size-aware policies (evict by value density, GreedyDual-Size). TTL is orthogonal: expiry by freshness need, eviction by capacity pressure; both should be configured, with maxmemory policy chosen deliberately (allkeys-lru/lfu versus volatile-* variants that only evict TTL'd keys, versus noeviction which errors writes).

Hit-ratio economics: moving from FIFO to W-TinyLFU on skewed workloads can raise hit ratio by several to tens of percent at the same cache size, which at scale is equivalent to large origin capacity savings. Conversely, if the working set fits comfortably, policy barely matters. Measure hit ratio by key class and simulate policies on access traces before committing fleet memory.

```text
LRU: evict min(last_access)   LFU: evict min(count) with aging
TinyLFU admission: admit candidate if freq(candidate) > freq(victim)
Redis approx-LRU: sample N keys, evict idlest (N=5 default)
```

```text
Cache full ─▶ policy picks victim: LRU oldest-touched | LFU rarest | TinyLFU admission test
Scan of cold keys: LRU flushes hot set; TinyLFU rejects cold candidates
```

## Worked example

Hypothetical: a 10 GB Redis cache serves a catalogue with Zipf popularity; the top 1% of products take 60% of reads. Nightly, a batch job scans 5 million cold product keys through the same cache. Under plain LRU, the scan evicts most hot entries; morning traffic hit ratio drops from 94% to 55% for an hour, tripling database load. Switching to allkeys-lfu with aging, or adding TinyLFU-style admission, keeps hot entries resident: scan keys are mostly rejected or evicted quickly, hit ratio stays above 92%, and DB load is flat. The alternative fix — routing batch scans around the cache — is also valid; policy and access-pattern hygiene together are best.

## Comparisons & trade-offs

| Policy | Signal | Scan resistance | Shifting workload | Overhead | Used by |
|---|---|---|---|---|---|
| FIFO | Insertion order | None | Poor | Minimal | Simple queues |
| LRU (exact/approx) | Recency | Poor | Good | List or sampling | Redis approx, OS page cache |
| LFU with aging | Frequency, decayed | Good | Moderate | Counters | Redis allkeys-lfu |
| TinyLFU/W-TinyLFU | Sketch frequency + window | Excellent | Good | Small sketch | Caffeine, high-hit-ratio libs |
| TTL only | Age | N/A | N/A | Timers | Freshness-bounded data |
| Random | None | Moderate | Moderate | Minimal | Surprisingly decent baseline |

## Failure modes & traps

- No maxmemory/eviction config, so Redis OOMs or the OS kills it instead of evicting.
- Volatile-* policies when few keys have TTLs, effectively becoming noeviction under pressure.
- LRU caches shared with scan/batch workloads that flush the hot set nightly.
- Pure LFU without aging hoarding last month's hot keys against today's working set.
- Ignoring per-entry overhead when sizing: 100M tiny keys may exceed memory in metadata alone.

## Interview follow-ups

**Q: LRU or LFU for a typical web cache?**

Start with LRU (or W-TinyLFU if the library offers it). Move to LFU-family when popularity is skewed and scans/one-hit wonders pollute the cache; measure hit ratio before and after.

**Q: Why does Redis approximate LRU?**

Exact LRU bookkeeping on every access costs memory and CPU; sampling a few keys and evicting the idlest gets most of the hit-ratio benefit at a fraction of the cost.

**Q: How do TTL and eviction interact?**

TTL enforces freshness; eviction enforces capacity. Configure both: TTLs from staleness budgets, maxmemory policy for pressure. Volatile policies only evict TTL'd keys — dangerous if most keys lack TTLs.

**Q: What is admission control in TinyLFU?**

New entries must prove higher estimated frequency than a victim to enter the main cache, filtering one-hit wonders and scans. A small recency window still captures burst locality.

**Q: When does policy not matter?**

When the working set fits in cache with headroom, or access is uniform random. Spend effort on sizing and key design first, policy second.

## Cheat sheet

- LRU = recency, LFU = frequency (needs aging), TinyLFU = sketch + admission.
- Scans flush LRU; frequency admission protects hot sets.
- Redis approximates LRU/LFU by sampling; set maxmemory policy deliberately.
- TTL for freshness, eviction for capacity — configure both.
- Hit-ratio gains from policy equal origin capacity at scale; measure on traces.

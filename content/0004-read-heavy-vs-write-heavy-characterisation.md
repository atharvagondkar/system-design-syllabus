---
title: Read-heavy vs write-heavy characterisation
group: 1 · Interview method & communication
order: 4
---
# Read-heavy vs write-heavy characterisation

> 1.1 Framing the problem · Priority P0

## Definition

A workload is **read-heavy** when read operations greatly outnumber writes (ratios of 10:1 to 1000:1 are common for feeds, catalogues, URL redirects), **write-heavy** when writes dominate or are the scarce resource (logging, telemetry, clickstreams, IoT ingestion), and **balanced** when both matter (chat, collaborative editing, marketplaces). Characterise by operations/second, bytes/second and cost per operation — a system can be read-heavy by count yet write-heavy by bytes if writes are large uploads.

## Intuition

The ratio decides where you may spend effort. When reads outnumber writes 100:1, it is rational to do expensive work once on write — denormalise, precompute feeds, build indexes, fan out to followers — to make each read trivial. When writes dominate, the opposite holds: accept writes with minimal synchronous work (append, acknowledge, process later) and pay at query time, because delaying ingestion loses data or back-pressures producers.

## Diagram

```text
Read-heavy:   Clients --reads--> Cache/Replicas --> Primary (few writes)
                           hit: most reads stop early

Write-heavy:  Clients --writes--> Partitioned log/store --> Async readers
                                  |  append + batch
                                  v
                           Compaction / indexing / aggregation

Ratio + skew + bytes decide which path is the hard one.
```

## How it works / Formal theory

Quantify three ratios, not one:

```text
op ratio    = read QPS / write QPS
byte ratio  = read bytes/s / write bytes/s
cost ratio  = (read QPS x cost/read) / (write QPS x cost/write)
```

Fan-out decision follows from the ratio. Fan-out-on-write (push) costs `followers` writes per post but makes timeline reads O(1) lookups; fan-out-on-read (pull) costs one write but merges `following` timelines per read. Push wins when reads per post are high and follower counts are modest; pull wins for celebrity accounts with millions of followers — hence hybrid designs.

Caching economics also follow:

```text
effective DB read QPS = read QPS x (1 - cache hit ratio)
hit ratio 95% at 100k read QPS  ->  5k QPS reaches the database
```

Write-heavy systems optimise for append throughput: log-structured storage, batching, partitioning by time or producer, and compaction in the background. Read-heavy systems optimise for locality: caches, CDN, read replicas, materialised views.

Skew matters as much as ratio. A read-heavy system where 1% of keys take 90% of reads (viral post, hot product) is a caching problem; uniform reads are a replica-count problem. Similarly, write skew creates hot partitions that cap throughput regardless of fleet size.

## Worked example (hypothetical)

Hypothetical social feed: 100M DAU, each reads 200 timeline items/day and posts 0.5/day.

```text
reads  = 100M x 200 / 86,400 = ~231,000 QPS avg (~700k peak)
writes = 100M x 0.5 / 86,400 = ~580 posts/s avg
ratio  = 400:1  -> strongly read-heavy
```

With average 200 followers, fan-out-on-write generates 580 × 200 = 116,000 timeline inserts/s — feasible for a partitioned store, and reads become single-key lookups served mostly from cache. But an account with 50M followers posting once would inject 50M inserts; hybrid handling (pull for mega-accounts, merge at read) caps that blast radius. Contrast a hypothetical metrics pipeline: 5M devices × 1 sample/10 s = 500,000 writes/s, reads are occasional dashboard queries. There, ingestion uses a partitioned log (Kafka-style), batching and columnar storage; a per-write database transaction would be absurd.

```text
read-heavy:  write -> fan-out/denormalise -> cache/replicas -> many readers
write-heavy: many producers -> append log -> batch/compact -> rare queries
```

## Comparisons & trade-offs

| Dimension | Read-heavy | Write-heavy |
|---|---|---|
| Optimise | Read latency, cache hit ratio | Ingest throughput, durability |
| Precompute | On write (materialise) | Lazily / in batch |
| Storage | Denormalised, many indexes | Append-only, few indexes, partitioned |
| Scaling lever | Replicas, CDN, cache tiers | Partition count, batching, backpressure |
| Typical failure | Cache stampede, hot key | Ingestion lag, partition hotspot, disk fill |
| Consistency | Stale reads often acceptable | Ordering/dedup at ingest is the fight |

## Failure modes & traps

- **Counting ops, ignoring bytes**: 100:1 by count but writes are 5 MB videos — bandwidth and storage are write-dominated.
- **Averaging away skew**: mean followers 200 hides the 50M-follower account that breaks fan-out.
- **Caching a write-heavy path**: cache invalidation churn with near-zero hit ratio wastes memory and adds latency.
- **Synchronous indexing on ingest**: secondary indexes per write cap throughput; defer to async builders.
- **Ratio drift**: launch day is write-heavy (signups, uploads); steady state turns read-heavy. Design for the phase that can kill you.

## Interview follow-ups

**Q: Ratio is 1:1 — what then?**
A: Neither precompute nor defer everything; chat-like systems need per-conversation ordering, presence and delivery state, so partition by conversation and keep both paths lean.

**Q: When does fan-out-on-write lose?**
A: When followers per author or write rate makes insert amplification exceed read savings — roughly when followers × writes approaches read QPS saved.

**Q: How does ratio affect database choice?**
A: Read-heavy favours replicas and cache-friendly key-value access; write-heavy favours LSM-tree stores with high append throughput over B-tree random writes.

**Q: Reads are heavy but must be fresh. Options?**
A: Short TTLs, write-through invalidation, or versioned reads; accept lower hit ratio and size the database for the miss stream.

**Q: What metric warns the characterisation was wrong?**
A: Cache hit ratio far below model, replica lag under write load, or ingest queue depth growing at peak.

## Cheat sheet

- Compute op, byte and cost ratios separately; skew beats averages.
- Read-heavy: spend on write (fan-out, denormalise), cache reads, replicas.
- Write-heavy: append fast, batch, partition, process asynchronously.
- DB read load = read QPS × (1 − hit ratio); 95% hits cut load 20x.
- Hybrid fan-out: push for normal accounts, pull for mega-accounts.

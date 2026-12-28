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

## Deep dive — derivations, edge cases and decision rules

### Write amplification versus read amplification, derived

Characterisation becomes a derivation once you price amplification. Let a logical write trigger $W$ physical writes (replicas, indexes, fan-out copies, compaction rewrites) and a logical read touch $R$ physical records. Total physical load per second is $\lambda_w W + \lambda_r R$, and the design question is which term dominates after your chosen materialisation. Fan-out-on-write sets $W \approx F$ for audience size $F$ while driving $R$ toward $1$; fan-out-on-read keeps $W \approx 1$ and pushes $R$ toward the number of followed accounts merged per timeline view. Push is cheaper in total operations when

$$
\lambda_{\text{post}} \times F \;<\; \lambda_{\text{read}} \times S,
$$

where $S$ is the merge width saved per read. With $580$ posts/s, $F = 200$, and $231{,}000$ reads/s, the left side is $116{,}000$ inserts/s against a right side in the millions, so push wins comfortably — until a single author with $F = 5 \times 10^7$ posts, when one logical write becomes fifty million physical writes and the inequality flips for that author alone. That is the mathematical origin of hybrid fan-out: the threshold is per-author, not per-system. Caching obeys a similar balance: a cache of hit ratio $h$ reduces database reads to $\lambda_r (1-h)$, so moving $h$ from $0.90$ to $0.99$ cuts database load tenfold, which is why working-set size relative to cache memory matters more than raw read QPS.

### Second worked example and sensitivity (hypothetical)

Hypothetical stock-quote service: 20,000 symbols, prices update 10 times/s per symbol during market hours, and 2M clients each watch a 20-symbol watchlist refreshing every 2 seconds. Writes are $20{,}000 \times 10 = 200{,}000$ updates/s; naive reads are $2\text{M} \times 20 / 2 = 20\text{M}$ symbol-reads/s, a $100{:}1$ read ratio that screams caching. But the working set is tiny — 20,000 symbols at 100 bytes is 2 MB — so the entire state fits in memory on every API server, and the correct design is broadcast: push each update once to all servers over a pub/sub channel ($200{,}000$ small messages/s per server, batchable by symbol), then serve reads locally with zero database involvement. Sensitivity flips the answer twice. If symbols grow to 5M illiquid instruments updating once a minute, writes fall to about $83{,}000$/s spread over a 500 MB state, and per-request cache lookup beats broadcast. If clients instead need historical bars, reads become range scans over time series and a columnar store enters. Ratio alone never decides; ratio times working-set size and freshness bound decides.

### Edge cases and failure analysis

Read-heavy systems die by stampede: a hot key expires, thousands of requests miss simultaneously, and the database receives a synchronised burst precisely on its most contended row; request coalescing, stale-while-revalidate, and jittered TTLs are the standard defences. Write-heavy systems die by compaction debt and partition skew: ingest looks healthy until background merges fall behind, read amplification climbs, and latency collapses non-linearly. Both die by mis-measured ratio when retries inflate one side — a struggling write path generates retry writes that masquerade as organic demand, a feedback loop that load shedding must break. Beware also the diurnal inversion: a news site is write-heavy for the ten minutes after a story breaks (publishing, comments, cache invalidation) and read-heavy for the following hours, so provisioning purely for the steady ratio leaves the publish path fragile exactly when it matters most.

### Decision rules and thresholds

Compute operation, byte, and cost ratios separately, then multiply by skew: if the top $1\%$ of keys carry over half the traffic, solve hot-key handling before fleet sizing. Choose fan-out-on-write when $\lambda_{\text{post}} F$ stays well under read savings and cap it per author, switching to pull above an audience threshold you state numerically. Invest in cache when the hot working set fits in affordable RAM and freshness tolerance exceeds a few seconds; otherwise spend on replicas or precomputation. For write dominance, require append-friendly storage, batching, and backpressure, and treat any synchronous secondary index on the ingest path as a throughput ceiling to justify explicitly.

### Sources

- DeCandia et al., Dynamo: Amazon's Highly Available Key-value Store, SOSP 2007: https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf
- RocksDB project, RocksDB Overview (log-structured merge-tree design): https://github.com/facebook/rocksdb/wiki/RocksDB-Overview

## Cheat sheet

- Compute op, byte and cost ratios separately; skew beats averages.
- Read-heavy: spend on write (fan-out, denormalise), cache reads, replicas.
- Write-heavy: append fast, batch, partition, process asynchronously.
- DB read load = read QPS × (1 − hit ratio); 95% hits cut load 20x.
- Hybrid fan-out: push for normal accounts, pull for mega-accounts.

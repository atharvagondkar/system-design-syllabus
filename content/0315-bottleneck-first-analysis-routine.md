---
title: Bottleneck-first analysis routine
group: 16 · Case playbooks & pattern recognition
order: 315
---
# Bottleneck-first analysis routine

## Definition
Bottleneck-first analysis is a routine for scaling a design: identify the resource that saturates first as load grows — CPU, memory, disk IOPS, network, a lock, a hot partition, a downstream quota — quantify its headroom, relieve it, then repeat, because relieving one bottleneck exposes the next. It replaces generic "add caching and sharding" with a sequenced argument tied to numbers: current utilisation, growth factor, and the specific mechanism that saturates.

## Intuition
A system scales like a chain fails: at its weakest link, and only there. Adding servers behind a saturated database, or caching in front of a CPU-bound encoder, changes nothing except cost. The routine forces the question "what breaks first at 10×, and how do you know?" — the answer, with arithmetic, is usually the difference between a senior and a mid-level design discussion.

## Diagram

```
[Design] --> [Utilisation per resource: rho = lambda/mu]
                    |  first to saturate = bottleneck
                    v
             [Relieve it] --> [Repeat: what breaks next?]
```

## How it works / Formal theory
Step 1: model load per tier from estimation (QPS, bytes, fan-out). Step 2: compute utilisation per resource using Little's Law and service limits:

```
Little's Law: concurrency L = arrival rate λ × latency W
utilisation ρ = λ / μ (service rate); queueing delay explodes as ρ -> 1
M/M/1 intuition: wait multiplier ≈ 1/(1-ρ); ρ=0.5 -> 2x, ρ=0.9 -> 10x
headroom factor = capacity / current load, per resource
```

Step 3: rank resources by headroom; the smallest is the bottleneck. Common first bottlenecks by archetype: single-writer database (write QPS, lock contention), hot partition/key (celebrity, viral item), connection count (chat gateways, DB connections), egress bandwidth (media), downstream rate limits (payment provider, push service), and algorithmic blowups (N+1 queries, O(n²) fan-out, unindexed scans). Step 4: relieve with the cheapest targeted lever — index, cache, batch, shard, queue-and-shed, precompute, approximate — and recompute. Step 5: iterate at 10× and 100×, noting where the architecture changes qualitatively (single node → sharded; synchronous → queued; exact → approximate).

Amdahl's law bounds parallel speedup when a serial fraction remains (a global lock, a single sequencer): speedup ≤ 1/(s + (1-s)/p). Universal scalability law adds coherency cost. These explain why "just add nodes" fails for contended resources and why partitioning the contended key beats replicating it.

## Worked example
Hypothetical URL shortener at 100M redirects/day ≈ 1,160 QPS average, 5,000 peak. Tier analysis: stateless redirect service, 5k QPS trivially horizontal. Database point lookups 5k/s — fine for one primary with replicas, but 90% of traffic hits 1% of links (Zipf), so a cache with 95% hit ratio drops DB load to 250 QPS. First real bottleneck at 10× (50k peak QPS): cache node network and hot-key concentration, relieved by client-side/local caching and key replication. At 100×: write path for link creation and analytics counting; counting moves to async stream aggregation. Each stage names resource, number, lever — no generic scaling soup.

Instrumentation should confirm the analysis in production: per-tier utilisation, queue depth, and saturation signals (the USE method) plus per-service rate, errors, and duration (the RED method) show which resource is actually approaching its ceiling before users feel it.

## Comparisons & trade-offs
| Bottleneck | Symptom | First lever | Next lever |
|---|---|---|---|
| DB write QPS | replication lag, lock waits | batch, async writes | shard by key |
| Hot partition/key | one shard saturated, others idle | replicate/cache hot key | split key, approximate |
| CPU (encoding, ranking) | latency at modest QPS | optimise, GPU, precompute | tiered/approx models |
| Connections | file-descriptor/memory limits | connection pooling, gateways | protocol change (push) |
| Egress bandwidth | CDN bill, NIC saturation | CDN, compression, lower bitrate | peer/edge caching |
| Downstream quota | 429s from provider | queue + backoff, cache | multi-provider, renegotiate |
| Lock contention | throughput flat as nodes added | shorten critical section | partition the lock |
| Disk IOPS | fsync latency, checkpoint stalls | batching, WAL tuning, SSD | LSM store, sharding |

## Failure modes & traps
Scaling the wrong tier because it is familiar ("add app servers") while the database saturates. Quoting average utilisation when queueing delay is driven by peak ρ near 1. Ignoring hot keys: aggregate capacity looks ample while one partition melts. Treating a downstream quota as infinite. Optimising throughput while the actual constraint is tail latency from a serial dependency chain. Declaring the design "scalable" without stating the factor and the next bottleneck — scalability is always "to X, then Y breaks".

## Interview follow-ups
**Q: Design works at current scale; what breaks at 10×?** A: Walk tiers with utilisation numbers, name the smallest-headroom resource, give the lever and the following bottleneck.
**Q: Throughput flat despite more servers?** A: Serial fraction or contended lock (Amdahl); find the shared resource, partition or shorten it.
**Q: Cache hit ratio high but DB still overloaded?** A: Misses concentrated on hot keys (stampede) or write path dominates; coalesce, negative-cache, examine write QPS.
**Q: Latency p99 bad, averages fine?** A: Queueing at high ρ, GC, retries, or a slow dependency in the chain; measure per-hop tail, add deadlines and hedging carefully.
**Q: When do you shard?** A: When one node's write/storage/connection ceiling is the proven bottleneck and cheaper levers (index, cache, batch) are exhausted.

## Cheat sheet
- L = λW; ρ = λ/μ; delay multiplier ≈ 1/(1-ρ) — headroom is latency insurance.
- Rank resources by headroom; relieve the smallest; repeat at 10× and 100×.
- Amdahl: serial fraction caps speedup regardless of node count.
- Hot keys defeat aggregate capacity; check distribution, not just totals.
- Always finish with "then X breaks next, relieved by Y".

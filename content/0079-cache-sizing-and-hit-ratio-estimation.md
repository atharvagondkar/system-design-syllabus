---
title: Cache sizing and hit-ratio estimation
group: 4 · Caching
order: 79
---
# Cache sizing and hit-ratio estimation

> 4.2 Cache failure modes & Redis · Priority P1
## Definition

Cache sizing is estimating how much memory a cache needs to hold the working set — the subset of data actually being re-read within a relevant time window — and hit-ratio estimation is predicting what fraction of reads that memory will serve without touching the database. Together they answer the two questions that decide whether a cache helps: how big must it be, and how much load will it actually remove? A cache far smaller than the working set thrashes; one far larger wastes money. The hit ratio, not the cache's raw size, determines database load.

## Intuition

Real access patterns are skewed: a small fraction of keys attracts most reads, roughly following a Zipf-like distribution where the k-th most popular item gets traffic proportional to 1/k^alpha. That skew is why caching works at all — you do not need to store everything, only the popular head of the distribution. But the curve has diminishing returns: the first gigabyte captures the hottest keys, the next gigabytes chase an ever-flatter tail. Sizing is finding the knee of that curve for your data, and being honest that doubling memory might move hit ratio from 92% to 95%, not to 99%.

## Diagram

```text
Access log/sample --> key frequency curve (Zipf-like)
  top keys = working set; size cache to cover hot set + overhead
Hit ratio vs size: steep early gains, long flat tail
DB load = read QPS x (1 - hit ratio); check miss cost, not just ratio
```

## How it works

**Working-set estimation.** Measure, do not guess: log key accesses (or sample them) over a representative window — peak hour, not daily average — and count distinct keys and their frequencies. The working set for a target hit ratio is the smallest set of hottest keys covering that share of reads. Multiply by average entry size including overhead (key + value + metadata; for Redis, budget roughly 50–100 bytes overhead per key beyond payload, more for small values).

**Hit ratio to database load.** The arithmetic that matters:

```
DB_reads_per_sec = total_reads_per_sec x (1 - hit_ratio)
hit_ratio 90%  -> DB sees 10% of reads
hit_ratio 99%  -> DB sees 1%   (10x less than 90%)
hit_ratio 99.9% -> DB sees 0.1%
```

Each extra nine cuts database load tenfold, which is why small hit-ratio improvements near the top are valuable and why a drop from 99% to 95% during an incident quintuples database traffic — often the real outage mechanism.

**Latency effect.** Average read latency is the weighted mix: `E[T] = h*T_cache + (1-h)*T_db`. With T_cache = 1 ms and T_db = 20 ms, h = 0.95 gives ~1.95 ms average, but the p95 sits at the database latency — tail latency is governed by misses until hit ratio exceeds the percentile you care about.

**TTL interaction.** Effective working set depends on TTL: entries expire, so a key read once per hour with a 5-minute TTL never hits. Sizing must consider re-read interval versus TTL; long TTLs raise hit ratio but serve staler data. Write rate matters too — frequently updated keys are invalidated often, shrinking their cache benefit.

**Eviction policy.** Under memory pressure, policy decides which keys survive. LRU suits recency-skewed workloads; LFU (or TinyLFU admission) resists one-hit wonders and scans polluting the cache; random eviction is surprisingly decent when the working set fits. Measure evictions/sec: sustained evictions of soon-to-be-reread keys mean the cache is undersized for its working set.

**Estimation shortcut.** If you cannot measure yet, assume Zipf alpha ≈ 0.8–1.0 for user-generated content popularity, model cumulative hit share of the top M of N keys, and present the result as a range with the assumption labelled. Interviewers reward the labelled assumption plus a plan to validate with access logs.

## Worked example (hypothetical)

Hypothetical: a catalogue service serves 50,000 reads/sec over 20 million products, average cached entry 2 KB including overhead. Access logs (assumed) show the top 200,000 products (1% of catalogue) take 80% of reads, top 1 million take 92%, top 4 million take 98%. Sizing: 1 million entries x 2 KB = 2 GB for 92% hit ratio, leaving 4,000 reads/sec to the database. Going to 4 million entries costs 8 GB and leaves 1,000 reads/sec. If the database comfortably handles 5,000 reads/sec, the 2 GB cache suffices with headroom; spend the difference on replication instead. But check the failure case: if the cache flushes and hit ratio collapses to near zero, the database faces 50,000 reads/sec — so you also need request coalescing, a warmed standby, or load shedding. Sizing for steady state and sizing for the bad day are both part of the answer.

## Comparisons & trade-offs

| Lever | Raises hit ratio by | Cost / risk |
|---|---|---|
| More memory | Capturing more of the tail | Diminishing returns, infra cost |
| Longer TTL | Fewer expiry misses | Staler data |
| Better eviction (LFU/TinyLFU) | Keeping truly hot keys | Complexity, tuning |
| Admission policy | Rejecting one-hit wonders | May reject keys about to get hot |
| Pre-warming | No cold-start misses | Warm-up traffic, stale preloads |
| Smaller values (compression/fields) | More entries per GB | CPU, partial-update complexity |

## Failure modes & traps

- **Sizing on total dataset size** instead of working set — either wildly over-provisioned or, worse, assuming it all fits when only the head matters.
- **Ignoring overhead:** payload-only maths can badly underestimate Redis memory for small values (overhead-dominated); measure real keys.
- **Average instead of peak:** working set at peak hour, during a sale, or after a viral event is what the cache must hold.
- **Hit ratio vanity:** 95% sounds great until you compute that the 5% misses are 2,500 qps against a database sized for 1,000.
- **Scan pollution:** a batch job reading every key once evicts the hot set under pure LRU; LFU admission or a separate cache pool fixes it.
- **No cold-cache plan:** deploys, failovers, and flushes reset hit ratio to zero; the database must survive the refill or traffic must be throttled.

## Interview follow-ups

**Q: How do you estimate cache size in an interview?** A: Estimate distinct hot keys from the access pattern (Zipf assumption if unmeasured), multiply by entry size plus overhead, then sanity-check the resulting hit ratio against database capacity for the miss stream.

**Q: Hit ratio dropped from 99% to 94% — why is the database melting?** A: Misses went from 1% to 6% of reads, a 6x increase in database load; near the top of the curve, small hit-ratio losses multiply miss traffic.

**Q: LRU or LFU?** A: LRU for recency-driven access, LFU/TinyLFU when popularity is stable and scans or one-hit wonders would pollute; many production caches combine admission filtering with LRU eviction.

**Q: How does TTL affect sizing?** A: Short TTLs shrink the effective working set to keys re-read within the TTL; sizing and TTL must be chosen together against the re-read interval distribution.

**Q: What hit ratio should you target?** A: Whatever leaves miss traffic comfortably within database capacity with headroom for a partial cache loss — often 90–99% depending on read volume; the target comes from the miss budget, not a universal number.

## Deep dive — derivations, edge cases and decision rules

Hit-ratio estimation starts from the popularity distribution. Under a Zipf law, the $k$-th most popular key receives share proportional to $k^{-\alpha}$, and the hit ratio from caching the top $M$ of $N$ keys is the ratio of generalised harmonic numbers $H_{M,\alpha}/H_{N,\alpha}$. For $\alpha = 1$ this reduces to $\ln M / \ln N$, which yields the sobering arithmetic that caching 1% of a catalogue captures only about $\ln(0.01N)/\ln N$ of reads; for $N = 10^7$ that is roughly 71%, not 99%. For $\alpha > 1$ the head dominates and small caches perform far better, while $\alpha < 1$ flattens the curve and caching struggles. The practical consequence is that $\alpha$ must be estimated from access logs — fitting the slope of log rank against log frequency — because assuming the wrong exponent mis-sizes the cache by orders of magnitude. TTL and write invalidation further cap the achievable ratio: a key re-read after interval $r$ with TTL $T < r$ can never hit, so effective hit ratio multiplies the popularity term by the fraction of re-reads arriving within TTL.

$$h(M) \approx \frac{H_{M,\alpha}}{H_{N,\alpha}}, \qquad \alpha = 1 \Rightarrow h \approx \frac{\ln M}{\ln N}, \qquad L_{DB} = \lambda(1-h)$$

Hypothetical second example: a video-metadata service reads 120,000 keys/s across 8 million videos, average entry 800 bytes including overhead, and log fitting gives $\alpha \approx 0.9$. Caching the top 400,000 entries costs about 320 MB and, by the Zipf estimate, captures roughly three quarters of reads, leaving about 30,000 queries/s for the database — too much if it is provisioned for 8,000. Sensitivity: reaching 93% hit ratio requires caching several million entries, on the order of 2–3 GB, still cheap; but if the true $\alpha$ is 0.7 rather than 0.9, the same memory captures materially less and miss load roughly doubles, which is why the estimate should be presented as a range and validated against a sampled trace replay. Doubling memory from the 93% point buys only a few further points of hit ratio, yet those points halve miss load again — near the top of the curve, small ratio gains are large load reductions, so the decision hinges on database headroom, not on the ratio's face value.

Edge cases break stationary-distribution reasoning. Popularity shifts: a viral key enters the head faster than LFU counters adapt, and yesterday's working set evicts today's. Scans and batch jobs inject one-hit wonders that, under pure LRU, flush the hot set; admission policies such as TinyLFU exist precisely to reject keys seen once. Entry-size variance means sizing by entry count misleads when a minority of large values consumes most memory; size by bytes with a measured size histogram. Correlated misses matter too: average hit ratio can look healthy while misses concentrate in bursts that exceed database capacity, so miss rate percentiles, not just the mean, belong in the sizing calculation. Cold start after deploy or failover resets $h$ to near zero, and refill time depends on how fast hot keys are re-requested, which the Zipf head makes mercifully fast for the most valuable entries.

Decision rules: derive required hit ratio from the miss budget, $h_{req} = 1 - L_{DB,max}/\lambda_{peak}$, then size memory to reach it under the fitted distribution with at least 30–50% headroom for popularity shift and overhead growth. If $h_{req}$ exceeds about 99%, question whether caching alone is the right mechanism and consider read replicas or materialised views. Re-fit $\alpha$ and the working set monthly, or after major product changes, and alert on evictions per second combined with falling hit ratio, which signals an undersized cache rather than a traffic change. Choose LFU-style admission when scans or one-hit wonders are present, LRU when recency genuinely predicts reuse. Always present sizing as a range tied to stated assumptions, with a trace-replay validation plan before committing to large memory purchases.

### Sources

- [Redis documentation](https://redis.io/docs/latest/)
- [Memcached](https://memcached.org/)

## Cheat sheet

- DB load = reads x (1 − hit ratio); each extra nine = 10x less DB traffic.
- Size for the working set (hot head of a Zipf-like distribution), at peak, including per-key overhead.
- p95 latency is miss latency until hit ratio > 95%.
- Watch evictions/sec and hit ratio together; plan for cold-cache refill.

---
title: Bottleneck hunting and scaling the design 10x/100x
group: 1 · Interview method & communication
order: 14
---
# Bottleneck hunting and scaling the design 10x/100x

> 1.3 Architecture narration & deep dives · Priority P0

## Definition

Bottleneck hunting is identifying the component that saturates first as load grows, and scaling analysis is showing the concrete next step at 10x and 100x load — which component changes, what mechanism replaces it, and what new bottleneck that creates. A design without a named first bottleneck is unfinished, because "add more servers" is only true for the stateless tier.

## Intuition

Systems saturate at their least parallelisable point: a single primary's write throughput, one hot partition, a global lock, a third-party rate limit, egress bandwidth. Everything else can be replicated. Interviewers ask "what breaks first at 10x?" to see whether you know where your own design's serial fraction lives. Answering with the component, its ceiling, and the load at which it binds is a strong senior signal.

## Diagram

```text
Load 1x:   Client --> LB --> App xN --> DB primary
Load 10x:  Client --> CDN --> Cache --> App x10N --> Read replicas
Load 100x: Client --> Edge --> Sharded cache/app --> Partitioned store
                              |
                    First saturated resource = bottleneck;
                    scale that tier, re-measure, repeat.
```

## How it works / Formal theory

Method: list components with required load vs ceiling, compute utilisation and headroom, rank by headroom ascending.

```text
component        load now    ceiling      headroom   at 10x
app tier         30k QPS     5k/server    add servers fine
primary DB write 8k/s        ~20k/s       2.5x       SATURATES
cache            200k ops/s  1M ops/s     5x         add nodes
hot key (viral)  3k/s        1 partition  ~1x        ALREADY HOT
egress           20 Gbps     CDN-backed   large      cost-bound
```

Utilisation near 100% is itself a failure mode: queueing delay grows as roughly `1/(1-utilisation)`, so a component at 90% utilisation has ~10x the queueing delay of one at 50%. Provision to 50–70% at peak.

Scaling moves by bottleneck type:

```text
stateless CPU      -> horizontal replicas behind LB
DB read load       -> cache, read replicas, denormalisation
DB write load      -> partition/shard by key, batching, async writes
hot key/partition  -> key splitting, aggregation, cache the hot value
fan-out            -> hybrid push/pull, tiered thresholds
bandwidth/egress   -> CDN, compression, regional serving
coordination       -> reduce scope (per-entity locks), async, CRDTs
third-party limit  -> queue + rate shaping, multiple providers, cache
```

At 100x, qualitative changes appear: single-region becomes multi-region, exact counts become approximate, synchronous becomes asynchronous, and cost per request must fall or the business model breaks. State which of these your 100x story invokes.

## Worked example (hypothetical)

Hypothetical booking service: 2k bookings/s peak now, primary DB handling writes plus availability reads.

10x (20k bookings/s): app tier scales out trivially. Primary write ceiling (~20k simple txns/s hypothetical) binds first, and seat-inventory rows for popular events are hot. Moves: cache availability reads (stale seconds, verified at booking), partition bookings by event/venue, keep inventory decrement as atomic conditional update per event partition. New bottleneck: cross-event reporting queries — served from a replica/analytics store, off the primary.

100x (200k bookings/s): single-region latency and the payment provider's rate limit (hypothetical 5k/s per merchant account) bind. Moves: regional cells with inventory partitioned by venue geography (a seat belongs to one region), payment requests queued with idempotency and multiple provider accounts, waiting-room admission control for onsale spikes. Consistency stays strong per seat because partitioning aligns with the invariant's scope.

```text
now:   LB -> app -> primary DB
10x:   LB -> app fleet -> cache + partitioned DB (by event)
100x:  regional cells (venue-owned inventory) + queued payments
```

## Comparisons & trade-offs

| Scaling move | Relieves | New cost / bottleneck |
|---|---|---|
| Read replicas | Read QPS | Replication lag, stale reads |
| Sharding | Write QPS, storage | Cross-shard queries, rebalancing |
| Caching | Read load, latency | Invalidation, stampede risk |
| Async queue | Burst absorption | Lag, ordering, dedup burden |
| Multi-region | Latency, availability | Consistency, conflict resolution |
| Approximation | Counting/ranking cost | Accuracy, user trust |

## Failure modes & traps

- **"Add servers" for stateful tiers**: replicas do not raise write ceilings.
- **Ignoring skew**: fleet capacity is irrelevant when one partition takes 50% of load.
- **Scaling the wrong axis**: 10x users vs 10x data vs 10x per-user activity stress different components; ask which.
- **No headroom policy**: designing to 95% utilisation guarantees queueing collapse at peak.
- **Forgetting cost scaling**: 100x load at constant cost/request may exceed revenue; efficiency becomes the bottleneck.

## Interview follow-ups

**Q: What breaks first in most designs?**
A: The primary database's writes or a hot key — the least parallelisable points.

**Q: How do you find bottlenecks in production?**
A: Saturation metrics per component (CPU, IOPS, queue depth, lock waits), load tests to ceiling, and tracing to see where time accumulates.

**Q: 10x traffic for one hour (event) vs permanently?**
A: Event: autoscale, admission control, cache aggressively. Permanent: re-architecture and cost optimisation become worthwhile.

**Q: When does sharding hurt?**
A: When queries span shards (global search, joins) or the partition key is skewed; scatter-gather latency tails follow.

**Q: How much headroom is right?**
A: Peak utilisation 50–70% for latency-sensitive tiers; more headroom where failure cost is high or scaling is slow.

## Deeper mechanics

Load testing and production telemetry turn bottleneck hunting from speculation into measurement. The signals to watch per component are utilisation, queue depth, latency percentiles and error rate — the USE method (utilisation, saturation, errors) applied resource by resource. Saturation (queueing) usually appears before utilisation hits 100%, because bursts and variance create queues at moderate average load. In interviews, stating how you would verify a claimed bottleneck — "I would load-test the primary to its write ceiling and watch WAL fsync latency and lock waits" — earns as much credit as naming it. Also distinguish throughput bottlenecks from latency bottlenecks: a component can have spare QPS capacity while its p99 latency, multiplied through fan-out, caps user experience. Finally, remember organisational bottlenecks at 100x: on-call load, deploy frequency, data-migration windows and cost approval can bind before any technical ceiling, and a scaling story that includes automation and cell-based isolation addresses them directly.

## Deep dive — derivations, edge cases and decision rules

Bottleneck hunting is an application of two laws. The first is the utilisation law: for any resource, utilisation $\rho = \lambda S$, where $\lambda$ is throughput through the resource and $S$ is mean service demand per request. A resource saturates when $\rho \to 1$, so its ceiling is $\lambda_{\max} = 1/S$, and headroom is the ratio $\lambda_{\max}/\lambda_{\text{peak}}$. Ranking components by headroom ascending identifies the first bottleneck without simulation. The second law governs what saturation feels like: queueing delay grows hyperbolically, approximated for a single queue by mean response time $R = \frac{S}{1-\rho}$. The practical consequence is that a resource at 50% utilisation already doubles response time over raw service, and the last 20% of capacity is bought with a fivefold latency penalty, which is why headroom policy is a latency decision, not waste.

$$R(\rho) = \frac{S}{1-\rho}, \qquad \rho = \lambda S, \qquad \text{headroom} = \frac{1}{\rho_{\text{peak}}}$$

Amdahl's law bounds the fix. If a fraction $f$ of the work is inherently serial — a single primary's commit log, a global counter, a lock — then no amount of parallel capacity speeds the system beyond $\frac{1}{f}$ overall, and scaling the parallel part merely makes the serial part dominate sooner. This is why 10x analysis must distinguish resources that replicate (stateless compute, read replicas, cache nodes) from resources that only partition (write throughput, hot keys) and resources that do neither (a third party's rate limit, a single region's egress quota). Each class has a different scaling move and a different residual ceiling, and conflating them produces the empty claim that everything scales horizontally.

**Second worked example (hypothetical).** Consider a hypothetical image-hosting API at 6,000 uploads/s peak. Each upload writes a 2 MB original to object storage, enqueues transcoding, and inserts a metadata row. Metadata inserts take 0.5 ms of primary service demand, so $\rho = 6{,}000 \times 0.0005 = 3.0$ server-equivalents — the primary is not the bottleneck if it can sustain several thousand inserts/s. Transcoding is heavier: 8 CPU-seconds per image means $6{,}000 \times 8 = 48{,}000$ CPU cores continuously at peak, by far the dominant cost. Egress for viewing is larger still: at 100 views per upload, reads are 600,000/s, and at 300 KB per view that is roughly 1.44 Tbps leaving the origin without a CDN. Sensitivity: if views per upload fall to 10, egress drops to 144 Gbps and transcoding dominates; if upload size doubles while views hold, storage and ingress double but the ranking is unchanged. At 10x uploads, metadata inserts reach 60,000/s and the primary's write ceiling binds, forcing partitioning by user or image ID — a qualitative change, whereas transcoding and CDN capacity merely multiply. The narration that earns credit names transcoding cost and egress first at 1x, then the metadata primary at 10x, showing the bottleneck moves.

Edge cases concentrate in skew and in shared resources nobody drew. A single viral object can saturate one cache node or one partition while fleet utilisation reads 5%; averages hide the bottleneck, so per-key and per-partition maxima belong in the analysis. Connection counts, file descriptors, ephemeral ports, and NAT table entries are finite resources that exhaust before CPU does in fan-out-heavy designs. Background work — compaction, rebalancing, backups, index merges — consumes the same IOPS as foreground traffic and peaks exactly during recovery, when headroom is already gone. Finally, downstream quotas (payment provider, SMS gateway, cloud API rate limits) are bottlenecks with no engineering fix, only queueing, caching, or multi-vendor strategies.

Decision rules: compute headroom for every component on the request path and name the minimum; if you cannot estimate a ceiling, say how you would measure it. Provision latency-sensitive tiers to peak $\rho \le 0.5$–$0.7$, batch tiers higher. Match the move to the resource class: replicate what is stateless, partition what is keyed, cache what is read-hot, queue what is bursty, approximate what is merely counted. At each scale step, state the new bottleneck the fix creates. And treat 100x as a redesign trigger — regions, consistency model, and unit cost all change — rather than a larger instance size.

### Sources

- Brendan Gregg, "The USE Method" (utilisation, saturation, errors): https://www.brendangregg.com/usemethod.html
- Google, *Site Reliability Engineering*, chapter on handling overload: https://sre.google/sre-book/handling-overload/

## Cheat sheet

- Rank components by headroom = ceiling ÷ peak load; lowest breaks first.
- Queueing delay ~1/(1−utilisation); provision peak at 50–70%.
- Match move to bottleneck: replicas≠writes, sharding≠hot key.
- 10x = partition/cache/async; 100x = regions, approximation, cost redesign.
- Always name the next bottleneck after each fix.

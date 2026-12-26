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

## Cheat sheet

- Rank components by headroom = ceiling ÷ peak load; lowest breaks first.
- Queueing delay ~1/(1−utilisation); provision peak at 50–70%.
- Match move to bottleneck: replicas≠writes, sharding≠hot key.
- 10x = partition/cache/async; 100x = regions, approximation, cost redesign.
- Always name the next bottleneck after each fix.

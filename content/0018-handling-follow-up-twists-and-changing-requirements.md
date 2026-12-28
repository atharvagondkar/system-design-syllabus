---
title: Handling follow-up twists and changing requirements
group: 1 · Interview method & communication
order: 18
---
# Handling follow-up twists and changing requirements

> 1.3 Architecture narration & deep dives · Priority P1

## Definition

A follow-up twist is a mid-interview requirement change — add search, go multi-region, support 100x traffic, make it exactly-once, handle a celebrity user — that tests whether the design extends gracefully or collapses. Handling it means identifying which assumption broke, tracing the impact through components, and modifying the smallest sufficient part rather than restarting.

## Intuition

Real systems evolve under changing requirements; the twist simulates that evolution in miniature. Interviewers are rarely testing the new feature itself — they are testing composure, impact analysis, and whether your earlier choices (partition key, event stream, ownership boundaries) were made with change in mind. A design built on an event log absorbs "add analytics/search/notifications" as a new consumer; a design with point-to-point coupling absorbs it as surgery.

## Diagram

```text
Agreed design (v1)
      |
      v
Twist: "now add X / 10x scale / new region"
      |
      +--> Which assumption broke? --> Resize affected tier
      +--> Which NFR changed?     --> Revisit trade-off
      +--> What stays valid?      --> Keep, say so explicitly
      |
      v
Design v2 = v1 + delta, not a restart
```

## How it works / Formal theory

A repeatable response protocol:

```text
1. Restate + quantify the twist: "Search over all posts, freshness <60s,
   5k QPS — correct?"
2. Locate impact: which assumption/ledger entry changed; which components
   are untouched (say so explicitly).
3. Extend, don't restart: add a component/consumer/index; modify the
   minimum existing piece.
4. Re-check NFRs: new latency, consistency, cost, failure modes.
5. Update diagram + ledger visibly.
```

Common twists and their canonical extensions:

```text
add search        -> async indexer consuming the write event stream;
                     inverted index; freshness = pipeline lag
go multi-region   -> regional cells, async replication, conflict policy,
                     latency/consistency re-negotiation
100x traffic      -> bottleneck hunt: partition, cache, approximate
exactly-once      -> idempotency keys + dedup store / ledger; at-least-once
                     delivery with idempotent consumers
celebrity/hot key -> hybrid fan-out, key splitting, dedicated cache
offline clients   -> local queue, sync protocol, conflict resolution (LWW/CRDT)
real-time updates -> WebSocket/SSE tier, pub/sub fan-out, presence
delete/GDPR       -> tombstones, crypto-shredding, index/cache purge paths
```

Design choices that buy twist-resilience in advance: an append-only event stream of core writes, clean service ownership, partition keys aligned with likely scaling axes, and idempotent APIs. Mentioning these as deliberate extensibility points — without over-building — earns credit before any twist arrives.

## Worked example (hypothetical)

Base design (hypothetical): photo app, uploads to object storage, metadata in partitioned DB, feed from cache. Twist at minute 35: "Add keyword search over captions and hashtags, results within a minute of posting."

Impact trace: write path gains an async consumer; read path gains a search service; feed, storage and metadata untouched. Extension: metadata service already publishes `photo_created` events (stated earlier for notifications); add indexer consuming the stream, building an inverted index (term → photo IDs, ranked by recency/engagement), sharded by term hash. Freshness = queue+index lag, target <60 s, monitored as a pipeline SLO. Query path: `GET /search?q=` → search service → index shards scatter-gather top-k merge, p99 budget 300 ms. New failure mode: indexer lag or poison event — dead-letter queue, replay from event log, index rebuild procedure. Cost: index size ≈ captions text only, small beside media storage.

```text
existing: upload -> metadata DB -> event stream -> notifications
twist adds:                         event stream -> indexer -> ((search index))
search: client -> search svc -> index shards -> photo IDs -> metadata/cache
```

The answer demonstrates extension because the event stream was a deliberate seam.

## Comparisons & trade-offs

| Response style | Signal |
|---|---|
| Panic / restart diagram | Fragile design, poor composure |
| Bolt on without impact trace | Unchecked NFR damage |
| Restate, locate impact, extend minimally | Senior evolution skill |
| Refuse scope ("out of scope") | Only valid if twist breaks agreed contract; usually loses marks |

## Failure modes & traps

- **Restarting from scratch**: discards forty minutes of agreed design; almost never necessary.
- **Ignoring the quantified change**: "add search" without QPS/freshness cannot be designed; ask or assume aloud.
- **Breaking existing NFRs silently**: synchronous indexing on the write path to satisfy search freshness, wrecking upload latency.
- **No failure story for the new part**: indexer lag, duplicate events, rebuild path omitted.
- **Defensiveness**: arguing the twist is unrealistic instead of designing for it.

## Interview follow-ups

**Q: Twist contradicts an earlier NFR (strong consistency + multi-region + low latency)?**
A: Surface the impossibility with RTT numbers and negotiate which constraint yields, per operation.

**Q: How do you prepare for twists without over-building?**
A: Seams, not features: event stream, ownership boundaries, idempotent APIs, sensible partition keys.

**Q: Twist arrives with 5 minutes left?**
A: Give the impact trace and extension sketch at HLD level, name the deep-dive you would do, and summarise.

**Q: Multiple twists in sequence?**
A: Update the ledger each time; watch cumulative complexity and say when a re-architecture beats another extension.

**Q: What if the twist is the real crux in disguise?**
A: Recognise it, reallocate remaining time to it, and say you are doing so.

## Deeper mechanics

Twists also arrive disguised as innocent questions: "how would you add admin tooling?", "what about users in another country?", "can it work during a provider outage?" Each is a scope or NFR change in miniature, and the same protocol applies — quantify, locate impact, extend minimally. Preparing a mental catalogue of extension patterns speeds this up: search implies an indexer over the event stream; multi-country implies residency and latency analysis; provider outage implies queueing, fallback or dual-vendor design; audit requirements imply an append-only log; personalisation implies a feature store and ranking path with freshness budgets. Equally important is recognising when a twist invalidates a foundational choice — for example a partition key that cannot support a newly required global query. Admitting that, estimating the migration (dual-write, backfill, cutover), and explaining how the original choice was reasonable under the original requirements demonstrates more seniority than pretending the design absorbs everything unchanged.

## Deep dive — derivations, edge cases and decision rules

A twist can be analysed as a delta to the requirements vector. The original design satisfies constraints on throughput, latency, consistency, geography, and cost; the twist perturbs one coordinate. Impact analysis is computing which components' sizing or mechanism depended on the perturbed coordinate. Components whose load formula contains the changed variable must be resized or replaced; components whose formula does not are provably untouched, and saying so is half the answer. This is why keeping estimation formulas visible matters: if database write load was derived as $\lambda_w = \text{DAU} \times \text{writes per user per day} / 86{,}400$, then a twist multiplying DAU by ten visibly scales exactly the terms containing DAU, while per-request latency terms stay fixed until utilisation effects kick in through queueing.

$$\Delta \text{load}_i = \frac{\partial \text{load}_i}{\partial x} \Delta x, \qquad \text{untouched if } \frac{\partial \text{load}_i}{\partial x} = 0 \text{ and no shared resource couples them}$$

Coupling is the subtlety: components can be indirectly affected through shared resources — a new search indexer consuming database IOPS, a new region's replication traffic consuming egress budget, a real-time tier holding connections that exhaust load-balancer capacity. The complete impact trace therefore checks three channels: direct load change, shared-resource contention, and invariant change. Invariant twists are the deepest: moving from eventual to strong consistency, or from single-writer to multi-writer, invalidates mechanisms rather than sizes, and no amount of added capacity repairs them. Recognising which channel a twist acts through determines whether the response is resizing, adding a consumer, or renegotiating a trade-off.

**Second worked example (hypothetical).** Suppose a hypothetical design for a food-delivery platform handles 3,000 orders/s peak with restaurant menus cached at the edge and order state in a partitioned store. Twist: live courier tracking on a map, positions updating every 5 seconds, 200,000 active couriers at peak, customers watching their courier. Quantify first: position writes are $200{,}000 / 5 = 40{,}000$ updates/s — an order of magnitude more writes than orders themselves — while reads are one watcher per active delivery, roughly 150,000 concurrent subscriptions. Impact trace: menu caching and order partitioning are untouched; the write path gains a high-frequency, low-value-per-write stream that must not land in the order store, so positions go to an in-memory geospatial tier keyed by courier, with only sampled positions persisted for dispute resolution. Delivery to watchers needs a WebSocket or SSE tier holding 150,000 connections, fanning each courier's updates to typically one subscriber — cheap fan-out, expensive connection count. Sensitivity: if update interval tightens to 1 second, writes quintuple to 200,000/s and client-side interpolation between 5-second updates becomes clearly preferable to raw frequency; if watchers per courier rise (family sharing), pub/sub fan-out replaces direct push. The design delta is two added components and zero modifications to the order path — the signature of a well-seamed original.

Edge cases include twists that contradict physics or each other: strong consistency, multi-region active-active, and single-digit-millisecond writes cannot coexist because coordination costs at least a cross-region round trip; the correct response derives that bound and negotiates which constraint yields per operation. A twist may also invalidate the partition key — adding a global leaderboard to a store partitioned by user forces scatter-gather or a separate aggregation path, and admitting the migration cost beats pretending otherwise. Cumulative twists are a further trap: each extension adds operational surface, and after several, the honest answer may be that a re-architecture now beats another bolt-on, with the crossover justified by complexity rather than taste. Finally, a twist arriving near the end tests triage: deliver the impact trace and extension sketch, name the deep dive you would run, and protect the summary.

Decision rules: restate and quantify the twist before touching the diagram — rate, freshness, scope, and which NFR it stresses. Trace direct, shared-resource, and invariant impact, explicitly listing untouched components. Extend through existing seams (event stream, ownership boundaries, idempotent APIs) before modifying working paths. Re-derive the one or two numbers the twist changes; do not re-estimate the whole system. If the twist breaks a foundational choice, say so, price the migration, and explain why the original choice was right under the original requirements.

### Sources

- Google Cloud Architecture Framework: https://cloud.google.com/architecture/framework
- Apache Kafka documentation (event-streaming concepts and consumers): https://kafka.apache.org/documentation/

## Cheat sheet

- Protocol: restate+quantify, locate impact, extend minimally, re-check NFRs, update board.
- Event stream seam absorbs search/analytics/notifications as new consumers.
- Say what is untouched — impact analysis includes non-impact.
- Never restart; never silently break an existing NFR.
- Prepare seams (events, ownership, idempotency), not speculative features.

---
title: High-level design walkthrough: request lifecycle narration
group: 1 · Interview method & communication
order: 11
---
# High-level design walkthrough: request lifecycle narration

> 1.3 Architecture narration & deep dives · Priority P0

## Definition

A high-level design (HLD) walkthrough traces one representative read and one representative write end to end through the diagram — client, edge, load balancer, services, cache, database, queues — naming protocol, data moved, and where state changes at each hop. It proves the boxes are connected by real flows rather than arranged decoratively.

## Intuition

Diagrams fail silently: arrows without direction, a cache nobody populates, a queue with no consumer, a database written by three services with no owner. Narrating a request's lifecycle forces each arrow to earn its place and exposes missing pieces (auth check, ID generation, invalidation) while they are still cheap to add. Interviewers listen for this narration as evidence you have operated systems, not just drawn them.

## Diagram

```text
Client --> DNS --> CDN/LB --> API service --> Cache --hit--> Response
                                  |              |
                                  |              miss
                                  v              v
                              Queue (async)    DB replica
                                  |
                                  v
                           Worker --> counters / email / indexing
```

## How it works / Formal theory

Standard skeleton to adapt, not recite:

```text
client -> DNS -> CDN/edge -> LB -> API gateway (auth, rate limit)
       -> stateless service tier -> cache -> database (primary/replicas)
                                   -> queue -> async workers -> stores/search
```

Narrate in hops with four facts each: what arrives, what is checked/computed, what state is read or written, what leaves. Include the failure branch at least once ("cache miss falls through to replica; replica lag means a just-posted item may be absent, so author reads route to primary").

Latency and load annotation per hop keeps the story quantitative:

```text
hop                 | added latency | load
CDN hit             | ~10-30 ms     | 95% of reads end here
LB + gateway        | ~1-3 ms       | all requests
service + cache hit | ~1-2 ms       | 5% of reads
DB query (indexed)  | ~2-10 ms      | cache misses + writes
async pipeline      | seconds       | writes only, off request path
```

Separate the **request path** (synchronous, latency-budgeted) from the **async path** (queues, indexing, notifications, analytics). Moving work off the request path is the single most common HLD improvement; naming what stays synchronous and why (payment authorisation, seat reservation) shows judgement.

Ownership rule: each dataset has one owning service that writes it; others read via API or replicated events. State this explicitly — shared-database multi-writer designs are a frequent silent flaw.

## Worked example (hypothetical)

Hypothetical link shortener, write then read. Write: client `POST /links {long_url}` with idempotency key → gateway authenticates and rate-limits (100/min/account) → service generates a 7-char base62 code from a counter range leased in blocks (no per-request coordination) → inserts `(code, long_url, owner, created_at)` with unique constraint → returns 201. Async: publish `link_created` for analytics initialisation; nothing else blocks.

Read: `GET /{code}` → CDN edge cache lookup; hit returns 302 in ~15 ms. Miss → LB → service → Redis lookup; hit 302 and asynchronously increments a sharded click counter via queue. Miss → database replica query by primary key (~3 ms), populate cache with TTL, 302. Negative caching for nonexistent codes (short TTL) blunts enumeration scans.

```text
write: client -> GW -> svc -> DB primary (unique code) -> 201
read:  client -> CDN --hit--> 302
                    --miss-> svc -> cache --hit--> 302
                                   --miss-> replica -> cache fill -> 302
click counting: queue -> aggregator (never on redirect path)
```

Numbers attached: hypothetical 20k redirect QPS peak, 95% CDN+cache hit ratio → ~1k QPS reaches replicas, trivially served. The walkthrough, not the box list, carries that argument.

## Comparisons & trade-offs

| Narration style | Effect |
|---|---|
| Box tour ("here is a cache, here is Kafka") | No flows, no ownership, weak signal |
| Single read trace only | Write path, consistency unexamined |
| Read + write + one failure trace | Complete; exposes invalidation and failover |
| Hop-by-hop with latency/load | Quantitative, budget-aware, senior signal |

## Failure modes & traps

- **Arrows without verbs**: label flows with protocol and payload ("HTTPS POST /links", "publish click_event").
- **Cache with no fill/invalidation story**: who populates it, what TTL, what happens on update?
- **Queue with no consumer or backpressure**: name workers, throughput, dead-letter handling.
- **Every service writes every table**: no ownership; consistency becomes unanswerable.
- **Auth appearing nowhere**: gateway or service checks identity on every mutating path.

## Interview follow-ups

**Q: Where does auth happen in your trace?**
A: Gateway validates token signature/expiry; service checks authorisation (ownership) because only it knows the resource.

**Q: What is synchronous in checkout and why?**
A: Inventory reservation and payment authorisation — user needs a definitive answer; email, analytics, recommendations go async.

**Q: Cache miss storm after deploy?**
A: Request coalescing/single-flight per key, staggered TTLs, warm-up; database sized for miss stream, not hit stream.

**Q: How does a write become visible to reads?**
A: Trace it: primary commit → replica apply (lag stated) → cache invalidation or TTL expiry; give the staleness bound.

**Q: Which hop fails first at 10x?**
A: Name it from the load annotations — usually the least-cached, most-serial hop.

## Deeper mechanics

Two narration refinements separate strong walkthroughs. First, state where each request is authenticated, authorised, rate-limited and validated, in that order: cheap rejections before expensive work is both a latency and a denial-of-service defence, and interviewers notice when auth appears only as an afterthought. Second, narrate the background loops that keep the system correct over time — cache warmers, reconciliation jobs, compaction, token cleanup, index rebuilds — because steady-state correctness usually depends on them more than on the request path. A compact way to include both is a short "control plane vs data plane" remark: the data plane serves requests, the control plane configures, scales and heals it, and control-plane failure should degrade change, not serving. Finally, when a hop crosses a trust or region boundary, say so; those crossings are where encryption, latency and compliance constraints attach, and marking them on the diagram pre-empts several follow-up questions.

## Cheat sheet

- Trace one read, one write, one failure; four facts per hop.
- Label arrows: protocol, payload, direction, sync vs async.
- Annotate latency and QPS per hop; check against budget.
- One owner writes each dataset; others read via API/events.
- Move everything non-essential off the request path.

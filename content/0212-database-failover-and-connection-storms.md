---
title: Database failover and connection storms
group: 10 · Reliability & SRE
order: 212
---
# Database failover and connection storms

## Definition

Database failover promotes a replica to primary when the current primary fails, restoring write availability. Connection storms are the secondary disaster: thousands of application instances simultaneously discovering the failure, retrying, and reconnecting to the new primary, overwhelming it with connection setup, authentication, and queued queries at its most fragile moment. The pair must be designed together, because a technically successful promotion followed by a self-inflicted connection flood still reads to users as an outage — and can knock the new primary over, triggering another failover cycle.

## Intuition

Imagine a stadium exit reopening after a blockage: everyone surges at once and the doorway jams worse than before. Applications behave identically — pooled connections die together, health checks fire together, retry timers align — unless jitter and backoff deliberately desynchronise them. The new primary is also at its weakest: cold caches, empty buffer pool, possibly replaying WAL. Failover design is therefore as much about pacing the crowd as about electing the new leader.

## Diagram

```
[App fleet: pools] ==connection storm==> [New DB primary]
   defences: proxy/pooler, backoff+jitter, cap pool size, warm caches
```

## How it works / Formal theory

Promotion mechanics: detect primary failure (with quorum/fencing discipline), select the most current replica, replay remaining WAL, increment epoch, and redirect clients via proxy, DNS, or service discovery. A proxy layer (PgBouncer, ProxySQL, cloud RDS Proxy) is the storm absorber: applications hold connections to the proxy, which queues, pools, and re-establishes a bounded number of backend connections to the new primary, so client reconnect behaviour is decoupled from database connection capacity.

```
storm size ≈ app_instances × pool_size   (500 × 50 = 25,000 connection attempts)
DB connection cost: memory per connection + auth + TLS + cache coldness
retry: exponential backoff, base 100 ms, cap ~30 s, full jitter mandatory
```

Client-side discipline: connection pools with validation on borrow, bounded pool sizes sized from database capacity rather than instance count, backoff with full jitter on reconnect, and circuit breakers that fail fast instead of queueing unboundedly. Query behaviour during failover matters too — writes in flight may or may not have committed, so applications need idempotency or outcome-unknown handling rather than blind retry of non-idempotent writes.

Warm standby practices reduce the fragile window: replicas with buffer pools kept warm, connection pre-establishment through the proxy, and read traffic already served by replicas so caches are hot. Failover drills measure the real numbers — promotion time, storm magnitude, error rate during transition — because the first full-scale test should not be the incident.

## Worked example

Hypothetical: 400 application instances each pool 40 connections to a PostgreSQL primary — 16,000 connections, already beyond sensible direct limits, mediated by a proxy holding 800 backend connections. The primary dies; without a proxy, 16,000 reconnect attempts with TLS and authentication hit the promoted replica in seconds, its CPU saturates on connection setup, health checks fail, and automation considers failing back. With the proxy, application connections survive, the proxy re-establishes its 800 backend connections with jittered pacing, queues queries briefly, and clients see a 20-second latency bump. Same promotion, radically different user experience — the storm, not the election, was the risk.

Read replicas complicate failover choices: promoting the most current replica may conflict with keeping read capacity, and redirecting read traffic during promotion adds load to survivors. Connection-pool settings on the client — validation queries, max lifetime, idle timeout — determine how quickly stale connections to a dead primary are detected and discarded; pools that validate lazily can serve errors for minutes after promotion succeeds. Measuring failover from the client's perspective, as error rate and latency over time, is the only number users would recognise.

## Comparisons & trade-offs

| Option | Strengths | Costs / when it loses |
|---|---|---|
| Direct connections, big pools | Simple topology, no proxy hop | Storm size = instances × pool; DB drowns in connection setup |
| Proxy/pooler layer | Bounds backend connections; absorbs reconnect surge | Extra hop and component to run highly available itself |
| Jittered backoff + breakers | Desynchronises retries; fails fast when hopeless | Brief error visibility; tuning per client library |
| Warm standby + pre-connected proxy | New primary starts hot; minimal fragile window | Standby cost; warmth must be verified, not assumed |

## Failure modes & traps

- Pool sizes chosen per instance with no global budget, so total connections exceed database capacity by an order of magnitude.
- Synchronised retry timers across instances creating periodic thundering herds against the recovering primary.
- Blind retry of non-idempotent writes whose commit outcome is unknown, duplicating orders or payments.
- Promoting a replica with cold caches to full production load instantly, with no slow-start or read shedding.
- Health-check flapping during promotion causing repeated failover/failback cycles.
- Failover tested only in staging with ten clients, never at production connection scale.

## Interview follow-ups

**Q1. Why do connection storms happen?** All pools die simultaneously, timers align, and every instance reconnects and replays queued work at once against a cold new primary.

**Q2. What does a proxy actually buy?** Connection multiplexing and pacing: thousands of client connections become a bounded backend pool, and reconnect surge is absorbed in the proxy queue.

**Q3. How should clients retry during failover?** Exponential backoff with full jitter, bounded attempts, circuit breaker, and idempotency for writes with unknown outcomes.

**Q4. How do you size pools?** From database capacity divided across instances with headroom, not from per-instance convenience; total connections are a global budget.

## Cheat sheet

- Storm size = instances × pool size; budget connections globally.
- Proxy/pooler absorbs reconnect surge; bound backend connections.
- Backoff with full jitter; breakers fail fast; writes need idempotency.
- Warm standby caches and pre-connected pools shrink the fragile window.
- Drill failover at production connection scale, not staging scale.

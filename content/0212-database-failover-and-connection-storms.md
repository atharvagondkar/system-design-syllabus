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

## Deep dive — derivations, edge cases and decision rules

Connection storms are arithmetic, not bad luck. If $I$ application instances each hold a pool of $P$ connections, the database faces up to $IP$ connection attempts when the primary moves, and each attempt costs TCP setup, TLS handshake, authentication and backend process or thread creation. If the new primary can complete $r$ authentications per second without saturating CPU, the storm drains in $IP/r$ seconds — during which health checks may fail and trigger another failover, resetting the clock. A proxy collapses $IP$ client connections into $B$ backend connections, so the database sees $B$ setups and the queue forms at the proxy, where queueing is cheap and observable. Pool sizing has a second derivation: by Little's law, connections needed equal query rate times query duration, so a tier running 20,000 queries/s at 5 ms needs only about 100 concurrently busy connections; pools of thousands mostly hold idle connections that become storm fuel. Retry behaviour multiplies load: with retry probability and synchronised timers, offered load during recovery can reach several times normal, so jittered exponential backoff is load shedding in time rather than in count.

$$Storm = I \times P, \qquad T_{drain}=\frac{IP}{r}, \qquad Connections_{busy}=\lambda_{query}\times W_{query}$$

Fencing matters as much as speed: the old primary must be prevented from accepting writes after promotion, by epoch checks, network isolation or storage fencing, or the system gains two primaries and a reconciliation problem worse than the outage.

**Second example (hypothetical).** A fleet of 250 instances with pool 30 presents 7,500 potential connections to a primary that can authenticate 300/s under load, so an unproxied failover needs about 25 s just for connection setup, with CPU spent on handshakes instead of queries. With a proxy holding 400 backend connections, setup is under 2 s and clients see queued latency rather than errors. Sensitivity: if instance count doubles to 500 through autoscaling while pool size stays 30, the unproxied storm doubles to 15,000 and drain time to about 50 s, even though query load may be unchanged — pool size must shrink as fleet size grows to keep $IP$ constant. If query duration halves through an index fix, busy connections halve, and pools can be cut aggressively with no throughput loss.

Edge cases beyond synchronised retries and cold caches: DNS-based redirection where clients cache the old primary's address beyond TTL; prepared statements and session state that break when a proxy reassigns backend connections mid-session; failover during a long-running transaction whose outcome is ambiguous, forcing application-level reconciliation; replica promotion choosing the most current replica, which may be the one serving critical reads, so promotion creates a read outage; and connection limits hit not at the database but at NAT gateways or load balancers counting flows. Also, automated failover tuned for speed can promote on a transient network blip, paying storm costs for a non-event — detection thresholds are part of storm prevention.

Decision rules: if $IP$ exceeds what the database can authenticate within the failover budget, then insert a proxy or shrink pools because the storm, not promotion, will dominate RTO. If query duration is milliseconds, then size pools from Little's law with modest headroom because large pools buy nothing but storm size. If writes are non-idempotent, then require idempotency keys before enabling automatic retry, because unknown commit outcomes will otherwise duplicate effects. If failover is automated, then require fencing and a minimum time between promotions because flapping multiplies storms. If the standby's caches are cold, then warm it or shed read load during promotion, because a cold primary at full load behaves like a smaller database.

### Sources
- [PostgreSQL Documentation — High Availability, Load Balancing, and Replication](https://www.postgresql.org/docs/current/high-availability.html)
- [PgBouncer — Configuration](https://www.pgbouncer.org/config.html)

## Cheat sheet

- Storm size = instances × pool size; budget connections globally.
- Proxy/pooler absorbs reconnect surge; bound backend connections.
- Backoff with full jitter; breakers fail fast; writes need idempotency.
- Warm standby caches and pre-connected pools shrink the fragile window.
- Drill failover at production connection scale, not staging scale.

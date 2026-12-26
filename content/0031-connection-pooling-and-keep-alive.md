---
title: Connection pooling and keep-alive
group: 2 · Fundamentals
order: 31
---
# Connection pooling and keep-alive

> 2.2 Performance concepts · Priority P1

## Definition

Connection pooling maintains a reusable set of established connections (to databases, caches, downstream services) so requests borrow rather than create them. Keep-alive is the HTTP/TCP mechanism that reuses one connection for many requests. Together they amortise handshake costs — TCP 1 RTT, TLS 1–2 RTT, database authentication and session setup — across thousands of operations.

## Intuition

Creating a connection is expensive and, at scale, dangerous: thousands of clients opening fresh connections per request exhaust ephemeral ports, flood servers with handshake CPU, and pile into TIME_WAIT. Pooling converts connection setup into a fixed cost and, equally important, acts as a concurrency limiter protecting downstream systems from unbounded parallelism.

## Diagram

```text
App instances x100 --pool 50 each--> 5,000 conns --X--> DB (chokes)
App instances x100 --pool 10 each--> PgBouncer --> 200 server conns --> DB
Keep-alive: reuse TCP/TLS; pool wait = queue, size for concurrency.
```

## How it works / Formal theory

Pool sizing follows Little's Law: concurrent usage = QPS × hold time.

```text
DB pool: 5,000 QPS x 5 ms query = 25 concurrent -> pool ~30-50
HTTP client pool per downstream: 2,000 QPS x 30 ms = 60 concurrent
Pool too small -> requests queue waiting for a connection (added latency)
Pool too large -> downstream overwhelmed; queueing moves into the DB,
                  memory per connection (DB: MBs each) explodes
```

A widely quoted pool-sizing heuristic (HikariCP folklore, not a law — benchmark your workload) is surprisingly small: connections ≈ (core_count × 2) + effective_spindle_count for the database server, because beyond CPU saturation extra connections only queue. Application fleets multiply pools: 100 app instances × pool 50 = 5,000 potential DB connections — hence external poolers (PgBouncer-style transaction pooling) between app tier and database.

Keep-alive parameters: idle timeout (server closes idle connections; client must handle reuse of a half-closed connection with retry on idempotent requests), max requests per connection (rebalancing across backends, especially HTTP/2), TCP keepalive probes for dead peers behind NATs/firewalls that silently drop idle mappings.

Failure mechanics: connection churn from short-lived clients fills TIME_WAIT (default ~60 s); a host with ~28k ephemeral ports per destination IP:port can open at most ~28k/60 ≈ 470 new connections/s to the same endpoint. That arithmetic alone mandates pooling/keep-alive for high-QPS service calls. Stale pooled connections after a downstream restart or failover cause error bursts unless pools validate or evict on error and retry idempotently.

```text
app instances (100) --pool 20 each--> pooler --200 conns--> DB primary
without pooler: 2,000 DB connections, most idle, memory + scheduler cost
```

## Worked example (hypothetical)

Hypothetical service calling a pricing API at 3,000 QPS, RTT 2 ms in-datacentre, TLS to downstream. Without keep-alive: 3,000 new TCP+TLS handshakes/s, each 2 RTT ≈ 4 ms added latency, ephemeral port consumption 3,000 × 60 s TIME_WAIT = 180,000 sockets — beyond per-destination limits, connections start failing. With pooling: concurrency = 3,000 × 0.01 s (10 ms call) = 30 connections reused indefinitely; handshake cost vanishes; downstream sees 30 steady connections. Incident variant: pool size left at default 5 while QPS grew — requests queue 6-deep for connections, p99 latency jumps 10x while downstream sits idle. Pool wait time is a first-class metric.

## Comparisons & trade-offs

| Setting | Too small | Too large |
|---|---|---|
| DB pool | Queueing for connections | DB memory/context-switch overload |
| HTTP pool | Serialised downstream calls | Downstream connection flood |
| Idle timeout | Churn, handshake cost | Stale connections, NAT drops |
| Max conn lifetime | Reconnect churn | Load imbalance across backends |

## Failure modes & traps

- **Pool multiplication across fleet**: per-instance pools × instances overwhelm the database; use a pooler.
- **No pool-wait metric**: latency blamed on downstream while requests queue locally.
- **Stale connection errors after failover**: validate on borrow or retry idempotent requests once.
- **Unbounded pool**: removes backpressure; downstream collapse instead of local queueing.
- **Long transactions holding connections**: pool starvation for everyone else; keep transactions short.

## Interview follow-ups

**Q: How big should a DB pool be?**
A: From concurrency maths and DB cores — often tens, not hundreds; fleet total matters, add a pooler.

**Q: Why do connections fail at high churn?**
A: Ephemeral port exhaustion with TIME_WAIT; ~ports/60s caps new connections/s per destination.

**Q: HTTP/2 and pooling?**
A: One multiplexed connection per backend; pool becomes connection count for balancing, cap lifetime/requests.

**Q: Pool exhausted — immediate mitigations?**
A: Shed load, fix slow queries holding connections, raise pool only if downstream has capacity.

**Q: Keep-alive timeout mismatch client vs server?**
A: Client reuses connection server just closed → errors; set client idle timeout below server's, retry idempotent once.

## Deeper mechanics

Pool behaviour during downstream failure deserves explicit design. When a database slows, connections are held longer, the pool empties, and application threads queue — the pool becomes the queueing point, which is actually protective if waits are bounded and excess load sheds fast with clear errors. Unbounded pool waits convert downstream slowness into application-wide thread exhaustion and cascading timeouts. Set pool acquisition timeouts shorter than request deadlines, and alert on wait-queue length. Connection validation strategy matters too: validating every borrow adds a round trip per query, while never validating surfaces stale connections as user errors; validate-on-error with retry, or lightweight periodic validation, balances the two. For HTTP client pools, per-route limits prevent one slow downstream from consuming every connection, mirroring bulkhead isolation. These settings — pool size, acquisition timeout, idle eviction, validation, per-route caps — are the operational surface interviewers probe after the sizing formula, because production incidents live in exactly these defaults.

## Cheat sheet

- Pool size from Little's Law: QPS × hold time, plus headroom.
- Fleet pools multiply: 100 × 50 = 5,000 DB connections; insert a pooler.
- Churn cap ≈ ephemeral ports ÷ TIME_WAIT (~470/s typical per destination).
- Monitor pool wait time and active/idle counts.
- Cap connection lifetime for rebalancing; handle stale-connection retries.

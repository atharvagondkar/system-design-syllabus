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

## Deep dive — derivations, edge cases and decision rules

A pool is a bounded queue in front of a scarce server, so its behaviour is governed jointly by Little's law and queueing delay, not by a magic connection count. Let $\lambda$ be arrival rate, $h$ mean hold time per borrow (query plus transaction idle time plus network), and $c$ pool size. Mean busy connections are $a=\lambda h$ Erlangs; utilisation is $\rho=a/c$. Stability needs $\rho<1$, but latency explodes well before that: for an $M/M/c$ approximation the probability an arrival waits is given by Erlang-C, and mean wait scales roughly as $1/(c-\lambda h)$ near saturation. Hence sizing to mean concurrency alone guarantees queueing at p95 hold times.

$$c \ge \lambda h_{p95} + z\sqrt{\lambda h_{p95}}, \qquad \rho=\frac{\lambda h}{c}\le 0.7\text{--}0.8$$

The square-root term is burst headroom: Poisson arrivals fluctuate by about $\sqrt{a}$, so a pool of 30 at $a=25$ ($\rho=0.83$) waits often, whereas 40 ($\rho=0.625$) rarely does. The opposing bound comes from the server: beyond roughly $2\times$ cores active queries, context switching, lock contention and buffer thrash reduce throughput per connection (the universal scalability law's contention term), so extra pool slots merely relocate the queue into the database where it is unobservable and unfair. Fleet arithmetic then caps the per-instance pool: $c_{\text{instance}} \le C_{\text{db budget}}/N_{\text{instances}}$, which is why transaction-mode poolers multiplex many client connections onto few server connections, at the cost of forbidding session state, prepared statements in some modes, and advisory locks held across transactions.

**Second worked example (hypothetical).** A checkout service runs 80 instances, each issuing 400 QPS of queries with $h=8$ ms mean, $h_{p99}=60$ ms during a slow index scan. Mean concurrency per instance is $400\times0.008=3.2$, so a pool of 10 looks generous. Sensitivity: if a downstream lock raises $h$ to 40 ms, concurrency becomes 16 per instance, $\rho=1.6$ against pool 10, and the wait queue grows at $\lambda - c/h = 400-250=150$ requests/s; a 2 s acquisition timeout is exhausted in seconds and errors cascade despite the database being only moderately loaded. Raising every pool to 50 instead presents $80\times50=4{,}000$ connections to a 16-core primary, where memory per backend and scheduler contention degrade the very hold time being chased. The correct sensitivity response is a pooler capping server connections near 64, short acquisition timeouts, and shedding non-critical queries.

Edge cases are mostly about state pinned to a connection: a transaction left open holds its slot through think time; a connection returned with uncommitted work, changed session variables, or a huge result set not yet drained poisons the next borrower; half-closed sockets after NAT idle expiry or a load-balancer drain surface only on first reuse, so the first request after idle pays the failure. HTTP/2 inverts the model — one multiplexed connection carries many streams, so pooling becomes balancing across backends and a single connection's flow-control window or head-of-line blocking at TCP level caps throughput; cap requests per connection to rebalance after deploys. Keep-alive timeout must be strictly shorter on the client than on server and intermediary, otherwise reuse races the peer's FIN.

Decision rules: size from measured $\lambda h$ at peak, target $\rho\le0.75$, alert on pool wait p99 and wait-queue length rather than active count alone, set acquisition timeout well inside the request deadline, cap total fleet connections against a stated database budget, add a transaction pooler once instances $\times$ pool exceeds roughly $5\times$ database cores, and validate connections on error with one idempotent retry instead of a ping per borrow. If wait time dominates, fix hold time (slow queries, long transactions) before enlarging the pool.

Operationally, graph active connections, idle connections, waiters and hold-time histograms on one dashboard, because the four curves together distinguish a pool that is too small from a database that is too slow. A rising waiter count with flat database CPU indicts pool size or hold time; rising database CPU with no waiters indicts query cost. Connection lifetime caps also deserve scheduling: recycling every connection at the same moment after a deploy creates a thundering herd of handshakes, so jitter expiry times across the fleet and stagger pool warm-up on instance start.

### Sources

- PgBouncer usage and pooling modes: https://www.pgbouncer.org/usage.html
- HikariCP pool-sizing analysis: https://github.com/brettwooldridge/HikariCP/wiki/About-Pool-Sizing

## Cheat sheet

- Pool size from Little's Law: QPS × hold time, plus headroom.
- Fleet pools multiply: 100 × 50 = 5,000 DB connections; insert a pooler.
- Churn cap ≈ ephemeral ports ÷ TIME_WAIT (~470/s typical per destination).
- Monitor pool wait time and active/idle counts.
- Cap connection lifetime for rebalancing; handle stale-connection retries.

---
title: Database connection management and proxies (PgBouncer)
group: 5 · Databases
order: 112
---
# Database connection management and proxies (PgBouncer)

> 5.3 Database types & specialised stores · Priority P1
## Definition

Database connection management governs how application instances open, pool, and reuse connections to a database, and proxies like PgBouncer sit between applications and Postgres to multiplex many client connections onto few server connections. This matters because a Postgres connection is a backend process costing megabytes of memory and scheduler overhead, so thousands of direct connections degrade the database itself. Pooling — in the application, in a proxy, or both — decouples the number of application workers from the number of database backends actually executing queries.

## Intuition

Each database connection is a dedicated phone line with an operator sitting at the end, even when nobody is talking. A thousand application servers each holding ten lines means ten thousand operators, mostly idle, consuming salaries (memory) and getting in each other's way when they do speak. A pool is a switchboard: callers share a modest set of lines, grabbing one only for the duration of a call. PgBouncer is a switchboard building in front of the database, letting tens of thousands of client connections share a few hundred real backends — provided calls do not depend on the same operator remembering previous conversations, which is exactly the session-state caveat.

## Diagram

```text
App fleet x300, pool 20 each = 6,000 conns --X--> Postgres backends
App fleet --> PgBouncer (transaction pooling) --> ~200 server conns
Postgres backend = process per connection; pooler multiplexes clients.
Caveat: session features (prepared stmts, LISTEN) break in txn mode.
```

## How it works

**Why connections are expensive in Postgres.** Each connection is a backend process (several MB RAM baseline, version/config-dependent, more with `work_mem` allocations), participates in lock/snapshot bookkeeping, and contends for CPU when active. Practical guidance: active backends beyond roughly 2–4x CPU cores add contention without throughput; total connections in the thousands actively harm performance. MySQL threads are cheaper per connection but not free; the pooling principle generalises.

**Application-side pooling.** Each app instance keeps a pool (HikariCP, pgxpool) of, say, 10–30 connections, sized by concurrency needs and database budget divided across instances. Pool sizing formula folklore (cores x 2 + spindles) matters less than the fleet arithmetic: instances x pool size must stay within the database's healthy backend count, including headroom for migrations, admin, and replicas.

```
healthy backends ≈ 100-400 for typical Postgres (workload-dependent)
fleet budget: instances x pool_size <= healthy backends
200 instances x pool 20 = 4,000 connections -> far too many direct
with PgBouncer: 4,000 client conns -> 200 server conns (transaction pooling)
```

**PgBouncer pooling modes.** Session mode: server connection assigned for the client's whole session — safe for session state, least multiplexing. Transaction mode: server connection assigned per transaction, returned at commit/rollback — the sweet spot for most web workloads, but breaks session-level features: prepared statements (mitigated in newer PgBouncer with `max_prepared_statements` support), `SET` session variables, advisory session locks, `LISTEN/NOTIFY`, and temporary tables. Statement mode: per statement, breaks multi-statement transactions — rarely usable. Choosing transaction mode requires auditing the application for session-state dependence, including ORM/driver behaviours.

**Queueing and timeouts.** When all server connections are busy, clients queue in the pooler; queue wait becomes part of query latency. Set pool sizes so utilisation stays below saturation, client timeouts so queueing fails fast rather than piling up, and monitor wait time as a first-class metric — rising pool wait with flat database CPU means pool too small or transactions too long; rising database CPU with full pools means the database is the bottleneck and bigger pools make it worse.

**Related proxies.** ProxySQL (MySQL) adds query routing, read/write splitting, and caching. RDS Proxy / Cloud SQL connectors provide managed pooling plus IAM auth and failover handling. PgCat and Odyssey are newer Postgres poolers with sharding/load-balancing features. The concepts transfer: multiplexing, mode semantics, queue management.

**Failover interaction.** Poolers smooth database failover by reconnecting server side while clients see brief errors/waits; transaction-mode pooling also enables moving clients between primaries/replicas per transaction for read scaling, with freshness caveats.

## Worked example (hypothetical)

Hypothetical: a service scales to 300 instances during peak, each with a pool of 20 → 6,000 attempted Postgres connections against a database healthy at ~300 backends. Symptoms before pooling: connection storms on deploy, memory pressure, context-switching, p99 latency climbing while queries themselves are simple. Introduce PgBouncer (two instances for HA) in transaction mode: 6,000 client connections multiplex onto 240 server connections. Audit first: the app uses prepared statements via its driver — enable PgBouncer prepared-statement support or switch driver to simple protocol; one feature uses session advisory locks — move it to transaction-scoped `pg_advisory_xact_lock`; `SET LOCAL` replaces session `SET` inside transactions. Result: database backends capped, queue wait monitored at p99 < 5 ms, deploys no longer thundering-herd the database. Pool sizing revisited quarterly as instance counts change.

## Comparisons & trade-offs

| Approach | Multiplexing | Session state | Complexity | Notes |
|---|---|---|---|---|
| App pool only | Per instance | Fully supported | Low | Fleet size multiplies connections |
| PgBouncer session mode | Weak | Supported | Medium | Mostly connection capping |
| PgBouncer transaction mode | Strong | Breaks session features | Medium + audit | Web workload sweet spot |
| Managed proxy (RDS Proxy) | Strong | Mostly transaction semantics | Low ops, cost | Failover/IAM benefits |
| Direct connections | None | Supported | None | Fine at small scale only |

## Failure modes & traps

- **Fleet arithmetic ignored:** pool size chosen per instance without multiplying by instance count.
- **Session-state breakage** in transaction mode: prepared statements, SET variables, advisory locks, temp tables failing subtly.
- **Pool as queue without timeouts:** requests pile up, latency explodes, cascading timeouts upstream.
- **Oversized pools** pushing the database into contention; more backends ≠ more throughput past core counts.
- **Single pooler instance** as new single point of failure; run HA pairs.
- **Long transactions/idle-in-transaction** holding server connections hostage in transaction mode.

## Interview follow-ups

**Q: Why pool connections at all?** A: Postgres backends are processes with memory/scheduling cost; thousands of connections degrade the database, while useful concurrency is bounded by cores.

**Q: PgBouncer transaction vs session mode?** A: Transaction mode multiplexes per transaction for maximum sharing but breaks session state; session mode is safe but barely multiplexes.

**Q: How do you size pools?** A: Start from healthy backend count for the database, divide across instances/proxies, monitor queue wait and database CPU, adjust — fleet arithmetic first.

**Q: What breaks in transaction pooling?** A: Prepared statements (unless supported), session SET, advisory session locks, LISTEN/NOTIFY, temp tables — audit and convert to transaction-scoped equivalents.

**Q: Pool wait rising — bigger pool?** A: Only if database CPU has headroom; if the database is saturated, bigger pools worsen contention — fix slow queries/transactions instead.

## Deep dive — derivations, edge cases and decision rules

Pool sizing is a queueing problem, not a memory problem alone. Model the server-connection pool as $c$ identical servers, each transaction holding a connection for mean service time $S$ (including the application's think time inside the transaction, which is often the dominant term), with arrivals at rate $\lambda$. Utilisation is $\rho = \lambda S / c$, and stability requires $\rho < 1$. The Erlang-C intuition, sharpened by the Kingman approximation for general service-time variance, says mean queue wait explodes as $\rho \to 1$:

$$
W_q \approx \frac{\rho}{1-\rho} \cdot \frac{c_a^2 + c_s^2}{2} \cdot \frac{S}{c}, \qquad c_{needed} = \lambda S + z\sqrt{\lambda S}
$$

The square-root staffing rule on the right is the practical derivation: provision mean concurrency $\lambda S$ (Little's law) plus a safety term proportional to its square root, where $z \approx 1$–$2$ buys wait probabilities in the low single digits. Note what is absent: application instance count. Multiplexing works precisely because $c$ depends on concurrent transactions, not on how many idle client connections exist. The second derivation concerns Postgres itself: beyond roughly $2$–$4\times$ CPU cores of *active* backends, extra backends add context switching and lock-manager contention, so effective service time $S(c)$ grows with $c$; throughput $\lambda = c/S(c)$ then has an interior maximum, and oversizing the pool past that knee reduces total throughput while inflating tail latency.

**Second worked example (hypothetical).** Take a hypothetical checkout API, separate from the 300-instance fleet above: peak $\lambda = 4{,}000$ transactions/s, mean connection hold $S = 8$ ms (5 ms of queries plus 3 ms of application logic between statements), on a 16-core database. Mean concurrency is $\lambda S = 32$, so square-root staffing gives $c \approx 32 + 1.5\sqrt{32} \approx 40$ server connections; utilisation $\rho = 0.8$, and Kingman with moderate variance ($c_s^2 \approx 4$ from occasional slow queries) predicts mean queue wait of a few milliseconds with a p99 in the tens of milliseconds. Sensitivity analysis: if a deploy adds an external API call inside the transaction, raising $S$ to 80 ms, mean concurrency jumps to 320 — ten times the pool — and the queue grows without bound at any plausible $c$ the database tolerates, because 320 active backends on 16 cores also inflates $S$ further through contention. Conversely, trimming $S$ to 4 ms by moving logic outside the transaction halves the needed pool to about 20. Doubling $c$ from 40 to 80 at the original $S$ cuts queue wait sharply but pushes active backends to $5\times$ cores during bursts, so database-side p99 may worsen even as pool wait improves; the optimum is where marginal queue saving equals marginal contention cost, typically near $\rho \approx 0.7$–$0.85$ with $c$ capped near $2$–$3\times$ cores.

Edge cases are mostly semantic. Transaction pooling silently breaks anything scoped to a session: `SET` without `LOCAL`, session advisory locks, `LISTEN/NOTIFY`, temporary tables, and prepared statements unless the pooler tracks them. Idle-in-transaction sessions are worse than slow queries because they hold a server connection while doing nothing; a single leaked transaction per minute can drain a 40-connection pool within the hour. Authentication and TLS handshakes to the pooler can dominate short transactions if clients reconnect per request. Poolers also hide database overload signals: clients see queue wait instead of connection refusal, so without wait-time metrics and client-side timeouts, overload presents as mysterious latency rather than clean shedding. During failover, a pooler may keep handing out connections to a demoted primary until health checks notice, so `server_lifetime` and reset queries matter.

Decision rules: size server pools from measured $\lambda S$ at peak, not from instance count, targeting $\rho \le 0.85$ and $c$ no larger than about $3\times$ database cores unless benchmarks prove otherwise. Set client pool sizes small (5–10) once a proxy exists, since queueing should happen in one observable place. Alert when pool wait p99 exceeds roughly 25% of transaction p99, or when waiters exceed $c$ for more than a minute — that indicates $S$ grew, not that $c$ is merely small. Enforce `idle_in_transaction_session_timeout` (for example 30–60 s) and statement timeouts so no client can hold a server connection indefinitely. Choose transaction mode only after auditing for session state; if more than a small fraction of traffic needs session features, split pools — transaction mode for the bulk, a small session-mode pool for the exceptions — rather than giving up multiplexing entirely.

### Sources

- [PgBouncer documentation](https://www.pgbouncer.org/)
- [PostgreSQL documentation](https://www.postgresql.org/docs/current/index.html)## Cheat sheet

- Connections are processes; healthy backends ~hundreds, app fleets want thousands.
- PgBouncer transaction mode multiplexes; audit session-state features first.
- Size by fleet arithmetic; monitor pool queue wait with timeouts.
- Run poolers in HA pairs; long transactions hold connections hostage.

---
title: Stateless vs stateful services
group: 2 · Fundamentals
order: 34
---
# Stateless vs stateful services

> 2.2 Performance concepts · Priority P0

## Definition

A **stateless service** keeps no client/session data in local memory between requests: each request carries or references everything needed (token, IDs), and any instance can serve any request. A **stateful service** holds state locally — sessions, connections, in-memory data structures, local disk — so requests must return to the same instance or state must be replicated/synchronised.

## Intuition

Statelessness is the foundational scaling move because it makes instances interchangeable: load balancers route freely, autoscaling adds/removes nodes without draining concerns, deploys are rolling restarts, and a crashed instance loses nothing but in-flight requests. Stateful tiers (databases, caches, WebSocket gateways, stream processors) are where the hard problems concentrate — which is why architecture pushes state into as few, purpose-built components as possible and keeps everything else stateless.

## Diagram

```text
Stateless: LB --> App A / App B / App C (any instance, any request)
                    |         state in DB/cache/session store
Stateful:  LB --sticky--> App A (session in local memory)
                    A dies -> sessions lost, deploys painful
```

## How it works / Formal theory

Where session state goes in a stateless design:

```text
1. Client-held token (JWT-style): signed claims, no server lookup;
   revocation hard, size limits, clock/expiry discipline
2. Shared session store (Redis-like): lookup per request (~0.5-1 ms),
   instant revocation, store is stateful tier to scale/protect
3. Database-backed sessions: durable, slower, usually cached in front
```

Sticky sessions (LB affinity) are the anti-pattern compromise: they reintroduce imbalance (one hot instance), complicate deploys, and lose sessions on instance death — acceptable only as a migration step.

Stateful service scaling mechanisms: partitioning/sharding (each node owns a key range), replication (leader/follower, quorum), consensus for coordination, consistent hashing for placement. Each adds failure semantics: failover, split-brain prevention, rebalancing data movement, replica lag.

The twelve-factor framing: processes are disposable, state lives in backing services. Caches are a grey zone — local in-memory cache makes an instance technically stateful but safely so if treated as disposable (miss = recompute), while correctness must never depend on local cache contents.

Connection state is unavoidable state: WebSocket gateways, database connection holders and stream processors are stateful by nature; design isolates them into a thin tier with presence/routing registries so the rest stays stateless.

Capacity consequence: stateless tier scales linearly with instances behind an LB; stateful tier scales by partitioning with coordination costs. Estimation should state both.

## Worked example (hypothetical)

Hypothetical e-commerce API: 30k QPS peak, sessions for 5M logged-in users.

Stateful version: session in app memory, sticky LB. Deploy kills sessions (users logged out), one instance with heavy users saturates while others idle, autoscaling-in drops carts. Stateless version: JWT access token (15 min) + refresh token in shared store; cart in database/cache keyed by user_id; any of 60 app instances serves any request; deploys roll freely; instance loss = retry.

```text
client --JWT--> LB -> any app instance -> session/cart store (Redis-like)
                                        -> DB (orders, inventory)
state concentrated in: session store + DB (both built for it)
app tier: disposable, autoscaled 20->80 instances by QPS
```

Session store sizing: 5M sessions × 500 B = 2.5 GB, replicated; lookup adds ~1 ms — budgeted in latency. Token-only alternative removes lookup but complicates revocation (logout, ban) — hybrid: short-lived JWT plus revocation list checked for sensitive operations.

## Comparisons & trade-offs

| Property | Stateless tier | Stateful tier |
|---|---|---|
| Scaling | Add instances, linear | Partition/replicate, coordination |
| Load balancing | Any instance | Affinity or key routing |
| Deploy/restart | Trivial, rolling | Draining, state handoff |
| Failure impact | In-flight requests only | Data/connection loss, failover |
| Latency | Possible store lookup | Local state is fast |
| Examples | API/app services | DB, cache, WS gateway, Kafka |

## Failure modes & traps

- **Hidden local state**: in-memory rate-limit counters or caches treated as authoritative; behaviour differs per instance.
- **Sticky sessions as architecture**: imbalance and deploy pain baked in.
- **JWT without revocation story**: stolen token valid until expiry; keep lifetimes short.
- **Session store as SPOF**: stateless app tier fronting an unreplicated session store.
- **Local disk uploads**: files written to instance disk vanish on restart; use object storage.

## Interview follow-ups

**Q: Where does session state live?**
A: Token, shared store, or DB — trade lookup latency vs revocation; state the choice and sizing.

**Q: Is a cache stateful?**
A: Yes, but disposable state; correctness must survive its loss, only latency suffers.

**Q: WebSocket tier scaling?**
A: Stateful gateways plus presence registry; app logic stays stateless behind them.

**Q: Rate limiting in stateless tier?**
A: Shared counters (Redis-like) or approximate local counters with periodic sync; exactness vs latency trade.

**Q: Why not make everything stateless?**
A: Data must live somewhere; concentrate state in systems built for durability/consistency.

## Deeper mechanics

State placement also determines deployment and scaling mechanics. Stateless tiers suit autoscaling groups and container orchestration: instances start fast, health checks gate traffic, and scale-in is safe. Stateful tiers need stable identities, persistent volumes, ordered startup and careful membership changes — the reason stateful operators and StatefulSet-style abstractions exist. Data gravity follows: computation migrates toward large state rather than moving state to computation, shaping region and cell design. Backup and disaster recovery differ correspondingly; stateless tiers are redeployed from images, stateful tiers are restored from snapshots and logs with tested RTO. Security posture differs too, since stateful stores concentrate sensitive data and attract encryption, access-control and audit requirements. A concise interview framing is that architecture is largely the art of deciding where state lives, how it is partitioned and replicated, and keeping everything else disposable — then the scaling, failure and deployment stories follow from that single decision.

## Deep dive — derivations, edge cases and decision rules

Statelessness converts scaling into arithmetic: if one instance serves $\mu$ requests/s at target latency and holds no session state, fleet capacity is $N\mu$ and the load balancer may use any distribution, including power-of-two-choices, without affinity constraints. The cost is that state must be fetched, so per-request latency gains a term for token verification or a store lookup, and the store itself becomes the stateful bottleneck whose capacity must satisfy

$$\lambda_{\text{store}} = \lambda_{\text{requests}}\times f_{\text{lookups}}, \qquad S_{\text{sessions}} = U \times s_{\text{session}} \times R_{\text{replication}}$$

where $f$ is lookups per request. A design that replaces local memory with three serial store round trips has traded a scaling problem for a latency and availability problem: composite availability multiplies across those dependencies, and tail latency compounds. Token-based designs remove the lookup but move cost into revocation: a self-contained token valid for lifetime $T$ cannot be withdrawn before expiry without a denylist lookup, reintroducing the store for sensitive operations. The hybrid equilibrium — short-lived access tokens, refresh tokens in a store, denylist checked only for high-risk actions — bounds exposure to $T$ while keeping the hot path lookup-free.

**Second worked example (hypothetical).** A platform serves 40,000 QPS with 8M active sessions of 600 B. A shared session store holds $8\text{M}\times600\text{ B}=4.8$ GB, about 14.4 GB with three replicas, trivially cache-resident; but if every request performs one lookup, the store absorbs 40,000 ops/s plus writes on login and cart change, needing sharding or clustering well before memory matters. Sensitivity: switching to 10-minute JWTs removes those 40,000 lookups/s and the store's availability from the request path, yet a banned account retains access for up to 10 minutes; shortening $T$ to 2 minutes cuts exposure fivefold while refresh traffic rises to $8\text{M}/120\text{ s}\approx67{,}000$ refreshes/s if all sessions refresh eagerly — worse than the lookup design. The optimum sits where refresh rate, revocation risk and store cost balance, typically $T$ of 5–15 minutes with lazy refresh.

Edge cases hide in supposedly stateless tiers: local caches that diverge per instance make rate limits and feature flags inconsistent by a factor of $N$; in-memory queues lose work on deploy; files written to local disk vanish on reschedule; WebSocket and long-poll connections pin clients to instances, so that tier is stateful and needs a presence registry mapping user to gateway, with messages routed rather than broadcast. Clock skew breaks token expiry validation at the margins, and oversized tokens inflate every request header, sometimes exceeding proxy limits. Stateful tiers fail differently: partition rebalancing moves data under load, leader failover pauses writes, and split-brain risks duplicate ownership without fencing.

Decision rules: default every request/response tier to stateless; concentrate state in purpose-built stores sized by the equations above; treat local cache as disposable and never authoritative; isolate connection-holding tiers behind a registry; choose token lifetime from revocation exposure, not convenience; and reject sticky sessions except as a dated migration step with an exit plan. In an interview, name where each piece of state lives, its size, its lookup rate, and its failure behaviour.

Migration from stateful to stateless tiers proceeds incrementally: externalise session reads first while still writing locally, dual-read to verify the store, then cut over writes and remove affinity. Load-balancer health checks should reflect dependency health cautiously, since marking every instance unhealthy when a shared store fails converts a partial outage into a total one. Finally, statelessness simplifies compliance and forensics because any instance's logs describe interchangeable behaviour, whereas stateful nodes each hold unique history that must be preserved before termination.

### Sources

- The Twelve-Factor App, processes and backing services: https://12factor.net/processes
- JSON Web Token, RFC 7519: https://www.rfc-editor.org/rfc/rfc7519

## Cheat sheet

- Stateless = any instance serves any request; state in tokens/shared stores.
- Benefits: linear scaling, free LB routing, rolling deploys, cheap failure.
- Stateful tiers scale by partition/replication/consensus — the hard part.
- Avoid sticky sessions; isolate unavoidable state (WS gateways, DBs).
- Size and replicate the session store; short-lived tokens + revocation plan.

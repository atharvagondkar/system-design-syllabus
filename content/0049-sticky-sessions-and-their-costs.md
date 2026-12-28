---
title: Sticky sessions and their costs
group: 3 · Load balancing & traffic
order: 49
---

# Sticky sessions and their costs

## Definition

Sticky sessions (session affinity) pin a client's requests to the same backend for the life of a session, via a load-balancer cookie, source-IP hashing, or a session ID the balancer inspects. The usual motivation is server-side session state held in local memory. The cost is that load balancing stops being free: hot backends cannot shed their pinned clients, deploys and failures disrupt sessions, autoscaling is blunted, and a single heavy client can saturate one backend while peers idle.

## Intuition

Stickiness is assigned seating in a restaurant where some tables order a banquet and others a coffee. The host cannot rebalance the room, a waiter going home strands their tables, and new waiters stand idle while veterans drown. It persists because it makes stateful applications work without redesign — the session data is simply wherever the client keeps returning to — but every operational event (deploy, scale, failure, traffic spike) becomes harder than it needs to be.

## Diagram

```text
Sticky:  Client --cookie: B3--> LB --> Backend B3 (always)
         B3 hot/dies -> imbalance, session loss, hard deploys
Escape:  Client --> LB --> any backend --> session store (Redis/DB)
         or signed cookie carries state; balance per request
```

## How it works / Formal theory

The load imbalance is quantifiable. With source-IP hashing, clients behind a corporate NAT or mobile carrier gateway share one source IP, so thousands of users can hash to one backend — the classic failure of IP-based affinity. Cookie-based stickiness distributes per client, but session duration and per-session load variance still produce imbalance: if 5% of sessions generate 50% of load (power users, long-lived WebSockets), whichever backends hold them run hot. Least-connections and P2C cannot help because pinned clients are not eligible to move. During deploys, draining must wait for sessions to end or break them; during scale-out, existing sessions stay on old backends, so new capacity only helps new sessions and relief is slow.

The standard escape is to externalise session state: store sessions in Redis or a database keyed by session ID, or carry state in a signed/encrypted cookie (JWT-style) so any backend can serve any request. Then balancing is per-request again, deploys are invisible, and backend failure loses no sessions. Costs move elsewhere: a Redis lookup per request (sub-millisecond in-region), session store availability becomes critical, and cookie-carried state has size limits (~4 KB per cookie) and revocation difficulty. A middle path is consistent-hashing affinity with bounded loads, used when local cache locality genuinely matters (e.g., in-memory model or connection state), accepting imbalance caps and spillover.

Some stickiness is legitimate: WebSocket connections are inherently pinned for their lifetime (handled by a gateway tier designed for it), and protocols with server-side state like some game servers or database connections need affinity. The design question is whether affinity is a deliberate, bounded choice with imbalance monitoring, or an accident of where session state happened to be stored.

```text
imbalance_driver: variance of per-session load x session lifetime
NAT effect: many users -> one source IP -> one backend (IP-hash affinity)
externalised session cost ≈ 1 KV lookup/request (sub-ms in-region)
```

```text
Client ──cookie: backend=B3──▶ LB ──▶ B3 (always, until cookie expires)
Stateless alternative: any backend ──▶ Redis session store ──▶ serve request
```

## Worked example

Hypothetical: 12 backends serve a web app with cookie stickiness and in-memory sessions. Average utilisation is 55%, but the hottest backend runs at 92% because it holds several long-lived enterprise sessions with heavy dashboards, while the coolest idles at 30%. p99 latency is set by the hot backend. A deploy draining one backend must either wait out 30-minute sessions or log those users out. Moving sessions to Redis (hypothetical 40,000 lookups/s, trivial for a small cluster) and balancing per-request with P2C evens utilisation to 53–57% across backends, drops p99 materially, and makes deploys and backend loss invisible to users. The session store becomes a tier to run highly available, which is a better problem than per-backend session fragility.

## Comparisons & trade-offs

| Approach | State location | Balance quality | Deploy/failure impact | Cost |
|---|---|---|---|---|
| Cookie stickiness | Backend memory | Poor under variance | Sessions break or drain slowly | None upfront, pain later |
| Source-IP hash | Backend memory | Very poor behind NAT | Same, plus NAT hotspots | None upfront |
| External session store | Redis/DB | Per-request, excellent | Invisible | Lookup latency, HA store to run |
| Signed cookie/JWT state | Client | Per-request, excellent | Invisible | Size limits, revocation hard |
| Bounded-load affinity | Backend cache | Capped imbalance | Partial disruption | Complexity, spill handling |

## Failure modes & traps

- Source-IP affinity in a world of carrier-grade NAT, where one IP can represent a city of mobile users.
- Sticky sessions masking statefulness until the first backend failure logs out thousands of users at once.
- Autoscaling that adds backends nobody uses because existing sessions remain pinned to the old fleet.
- Session cookies without expiry or with balancer-set cookies that break when backends are replaced, causing affinity to silently reset.
- Keeping stickiness after externalising state 'just in case', retaining all the costs and none of the benefits.

## Interview follow-ups

**Q: When is stickiness the right choice?**

When the state genuinely cannot move cheaply: WebSocket gateways, in-memory computation with large local state, or legacy apps being migrated. Then bound it, monitor per-backend imbalance, and plan the exit.

**Q: How do you migrate off sticky sessions?**

Externalise session state first while keeping affinity, verify hit rates and latency, then remove affinity and switch to per-request balancing. Rollback is re-enabling the cookie.

**Q: Why is IP-hash affinity especially bad?**

NAT aggregation: corporate proxies and mobile carriers funnel many users through few IPs, so hashing concentrates them on few backends. Cookie affinity at least distributes per client.

**Q: Does stickiness help cache locality enough to justify it?**

Rarely for session data; sometimes for large local caches where consistent hashing with bounded loads gives locality with an imbalance cap. Measure hit-rate gain versus imbalance cost.

**Q: What breaks during deploys with stickiness?**

Draining waits for sessions or breaks them; new backends get only new sessions, so capacity relief lags. Both effects vanish with externalised state.

## Deep dive — derivations, edge cases and decision rules

Stickiness converts load balancing from a per-request choice into a placement problem with long-lived, unequal weights. Model each session $j$ as generating load $x_j$ over its lifetime; a backend's load is the sum of its pinned sessions, so imbalance depends on the variance of $x_j$ and on how many sessions each backend holds. If session loads were identical, cookie affinity would balance well. With heavy-tailed session load — a small fraction of sessions generating most requests — the sum over a backend's sessions has high variance, and the maximum over $n$ backends sits well above the mean even with perfect initial assignment. Worse, assignment happens at session start, when future load is unknown, and cannot be revised as a session turns heavy. The imbalance is therefore structural, not a tuning failure, and it grows with session lifetime because long sessions prevent the averaging that reassignment would provide.

$$\text{backend load} = \sum_{j \in \text{pinned}} x_j, \qquad \text{imbalance} \approx \frac{\max_i L_i}{\bar{L}} \ \text{grows with}\ \mathrm{Var}(x_j)\ \text{and session lifetime}$$

Source-IP affinity adds aggregation on top of variance. If many users share one egress IP through carrier-grade NAT or a corporate proxy, they form a single indivisible placement unit whose load can exceed a whole backend's fair share. Cookie affinity at least places users individually. The escape routes move state rather than placement: an external session store makes every request movable at the cost of a lookup and a highly available store, while signed client-carried state removes the lookup but limits size and makes revocation hard. Bounded-load consistent hashing is the middle option when locality has real value, capping imbalance at $(1+\varepsilon)$ times average and spilling excess sessions to the next node, at the cost of some sessions losing their local state anyway.

**Hypothetical sensitivity analysis.** Take 16 backends, 80,000 concurrent sessions, and a load distribution where the top 2% of sessions generate 40% of requests. Mean utilisation is 60%, but simulation-style reasoning suggests the hottest backend plausibly runs 1.4–1.7 times the mean, i.e. 84–102% utilisation, so p99 latency is set by placement luck rather than fleet capacity. Sensitivity to session duration is direct: halving average session lifetime doubles the rate at which placement can be revised and noticeably tightens the load distribution, while doubling lifetime locks in early mistakes. Sensitivity to fleet size is weaker than intuition suggests, because adding backends only attracts new sessions; existing heavy sessions stay pinned, so scale-out relief arrives at the session-churn rate, not instantly. Externalising sessions to a store handling a hypothetical 25,000 lookups per second at sub-millisecond latency removes the placement constraint entirely in this scenario, and per-request balancing then holds backends within a few percent of each other.

Edge cases include affinity cookies that outlive backend replacement and pin clients to a target group member that no longer exists, WebSocket and long-polling workloads where pinning is inherent and must be handled by a gateway tier, and deploy draining that must choose between waiting out sessions and logging users out. Stickiness also interacts with autoscaling metrics: average CPU can look moderate while one backend saturates, so scaling signals should use maximum or p95 backend utilisation. Security review matters too, because affinity cookies that encode backend identity can leak topology and, if unsigned, be manipulated to target a specific backend.

Decision rules: treat stickiness as a deliberate, bounded exception with an exit plan, not a default. Prefer externalised session state or signed tokens so requests are movable; reserve affinity for genuinely immovable state such as live connections or large local computation, and then use bounded loads with imbalance monitoring. Never use source-IP affinity where NAT aggregation is plausible. Alert on the ratio of hottest-backend to mean utilisation, set affinity cookie lifetimes as short as the application tolerates, and rehearse backend loss to confirm what users actually experience when pinned sessions are displaced.

### Sources

- [AWS Elastic Load Balancing sticky sessions](https://docs.aws.amazon.com/elasticloadbalancing/latest/classic/elb-sticky-sessions.html)
- [HAProxy configuration manual: persistence](https://docs.haproxy.org/2.8/configuration.html)

## Cheat sheet

- Stickiness trades balance, deployability, and failure tolerance for local state.
- IP-hash affinity collapses behind NAT; cookie affinity still imbalances under variance.
- Externalise sessions (Redis/DB) or carry signed state in cookies.
- Legitimate affinity: WebSockets, immovable state — bounded and monitored.
- Autoscaling and draining only work properly when requests are movable.

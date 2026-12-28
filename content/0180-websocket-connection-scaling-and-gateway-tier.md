---
title: WebSocket connection scaling and gateway tier
group: 9 · Real-time & geo
order: 180
---
# WebSocket connection scaling and gateway tier

## Definition
WebSocket scaling maintains millions of long-lived, bidirectional connections between clients and a gateway tier that terminates sockets, authenticates, tracks which user/device is connected where, and routes messages between application services and the right connection. The gateway tier is stateful by necessity — a connection lives on one machine — so scaling means many gateway nodes plus a routing/presence layer that knows where each connection lives.

## Intuition
HTTP scaling assumes stateless requests any server can handle. A WebSocket is a held-open phone line: the server that accepted it must be the one to speak on it. That inverts the design: gateways hold connection state and do minimal logic, application services stay stateless and ask the gateway tier to deliver to a user, and the system needs a directory mapping users to gateway nodes that updates as connections come and go.

## Diagram

```
[Clients: WebSockets] --> [Gateway tier: conn registry] --> [Services]
                                ^   pub/sub routing by user/channel
                                +----------------------------------+
```

## How it works / Formal theory
Each connection costs file descriptors, kernel buffers, and application memory: budget roughly 10–100 KB per idle connection depending on buffers and runtime. A well-tuned node (epoll/kqueue event loop, raised fd limits, tuned TCP buffers) holds 100k–1M connections; practical fleets plan 50k–200k per node with headroom. Heartbeats (ping/pong every 20–60s) detect dead connections and keep NAT/firewall mappings alive; idle timeouts must exceed heartbeat intervals. Routing: services publish messages to a pub/sub or queue keyed by user/channel; gateways subscribe to topics for their connected users, or a connection registry (Redis, etcd) maps user → gateway and services send directly. Fan-out to channels happens at gateways holding subscribers.

```
nodes_needed = peak_connections / connections_per_node (with headroom + AZ redundancy)
memory ≈ connections x per_connection_overhead
heartbeat traffic = connections / heartbeat_interval messages/sec
```

Load balancing uses L4 or L7 with long-lived connection awareness; deploys drain connections gradually (stop accepting, let clients reconnect with jittered backoff) to avoid reconnect storms. Backpressure per connection: a slow client must not buffer unboundedly — cap outbound queues, drop or disconnect slow consumers, prioritise control messages. TLS termination at the gateway or edge; session resumption reduces reconnect cost.

## Worked example
Hypothetical: a chat product peaks at 5 million concurrent connections. At 100k connections/node with headroom, that is 50 nodes minimum; spread across 3 AZs with capacity to lose one, provision ~75 nodes. Per-connection overhead 30 KB gives 3 GB per node just for connection state at 100k. Heartbeats every 30 seconds generate 5M/30 ≈ 167k ping/pong messages/sec fleet-wide — trivial bandwidth, but timer management must be efficient (timing wheels, not per-connection threads). Message delivery: 200k messages/sec inbound, each fanned out to an average of 3 devices = 600k deliveries/sec routed via pub/sub to gateways. A gateway deploy drains 100k connections; clients reconnect over 5 minutes with jitter, adding ~333 connections/sec — negligible. Without jitter, 100k simultaneous reconnects with TLS handshakes would spike CPU across the fleet.

Protocol choices on top of the socket matter too: message framing with type and ID fields, acknowledgements for critical messages, compression (permessage-deflate) traded against CPU and the CRIME-style risks of compressing secrets, and binary formats for high-rate streams. Keep the gateway's job narrow — authenticate, route, enforce limits — and push semantics to services that can deploy independently.

## Comparisons & trade-offs

| Approach | Connection scale | Routing | Notes |
|---|---|---|---|
| Gateway tier + pub/sub | Millions | Topic per user/channel | Gateways subscribe selectively |
| Gateway + connection registry | Millions | Direct to owning gateway | Registry consistency/churn |
| Sticky sessions to app servers | Limited by app tier | Load balancer affinity | Couples app deploys to connections |
| Managed service (API Gateway WS, Ably/Pusher) | Provider-managed | Provider | Cost per message/connection, less control |
| Long polling fallback | Lower | Request/response | For hostile networks; more overhead |

## Failure modes & traps
- Per-connection threads or heavyweight objects collapsing memory at 50k connections.
- Reconnect storms after deploys/outages without jittered exponential backoff on clients.
- Unbounded outbound buffers for slow clients exhausting gateway memory.
- Heartbeat interval longer than NAT/load-balancer idle timeouts, causing silent disconnects.
- Gateway nodes doing business logic, so app deploys drop connections.
- No per-user connection limits: one account opens thousands of sockets.
- Presence/routing registry becoming the bottleneck under connection churn.

## Interview follow-ups
**Q1: How many connections can one server hold and what limits it?** File descriptors, memory per connection, CPU for TLS/heartbeats; event-loop servers reach 100k–1M idle connections with tuning, but plan with headroom and AZ loss.
**Q2: How does a service send a message to a specific user?** Look up user → gateway(s) in the registry or publish to the user's topic; gateways deliver to local sockets. Handle multiple devices per user.
**Q3: Deploying gateways without dropping everyone?** Drain: stop new connections, signal clients to reconnect with jitter over minutes, then terminate.
**Q4: A client stops reading. What happens?** Outbound queue fills; cap it, then drop messages or disconnect the slow consumer to protect the node.

## Deep dive — derivations, edge cases and decision rules

Gateway capacity is bounded by whichever resource exhausts first, and each bound has its own derivation. Memory: with per-connection overhead $m$ (socket buffers, TLS state, application objects, outbound queue cap), a node with usable RAM $M$ holds at most $M/m$ connections, and $m$ is dominated by buffer choices — a 64 KB send buffer plus 64 KB receive buffer per socket already commits 128 KB before application state, so buffer autotuning limits matter more than language runtime. File descriptors and ephemeral ports bound differently: inbound connections consume one fd each, so `ulimit` and kernel `fs.file-max` must exceed target connections with margin, while outbound connections from a gateway to backend services are bounded by source ports per destination, about 64k per source IP. CPU: heartbeat processing costs $N/\tau$ messages per second for $N$ connections and interval $\tau$, and TLS handshakes on reconnect cost roughly 0.5–2 ms of CPU each with session resumption, ten times that for full handshakes. The reconnect storm is therefore a CPU problem before it is a bandwidth problem: $N$ clients reconnecting over window $W$ need $N \cdot c_{hs} / W$ cores just for handshakes, where $c_{hs}$ is per-handshake CPU seconds. Presence churn has a similar bound: each connect/disconnect writes to the registry, so registry write rate equals connection churn, and a fleet of $N$ connections with mean session length $L$ generates $2N/L$ registry operations per second at steady state.

$$N_{node} \le \min\left(\frac{M}{m},\ \mathrm{fds},\ \frac{\mathrm{cores} \cdot \tau}{c_{hb}}\right) \qquad \text{cores}_{reconnect} = \frac{N \cdot c_{hs}}{W}$$

Hypothetical second example: a live-sports app peaks at 12 million concurrent connections during finals, with mean session length 45 minutes. At 150k connections per node and capacity to lose one of three AZs, provision $12\mathrm{M}/150\mathrm{k} \times 1.5 = 120$ nodes. Per-connection overhead measured at 24 KB gives 3.6 GB per node for connection state. Churn at steady state is $2 \times 12\mathrm{M} / 2700\ \mathrm{s} \approx 8{,}900$ registry writes per second — a Redis cluster handles this, but a single-node registry would not, and presence fan-out to friends multiplies it further. The dangerous moment is a gateway AZ failure dropping 4 million connections: if clients reconnect with jitter over 10 minutes, handshake load is $4\mathrm{M}/600 \approx 6{,}700$ per second, about 7–13 cores fleet-wide with resumption. Without jitter, if most retry within 5 seconds, the rate is 800,000 per second and the surviving gateways melt under handshake CPU, dropping existing connections and cascading. Sensitivity: halving heartbeat interval from 30 s to 15 s doubles heartbeat messages to 800k per second fleet-wide, still small bandwidth but doubling timer-wheel and NAT-refresh work; the real cost of short heartbeats is mobile battery, which is a product decision.

Edge cases: load balancers with idle timeouts shorter than heartbeat intervals silently kill connections that look healthy to both ends, so heartbeat must be under half the smallest timeout in the path. Half-open connections after client network loss linger until heartbeat failure, inflating connection counts and presence accuracy. Message ordering across reconnects needs per-channel sequence numbers, because a client that reconnects to a different gateway may receive newer messages before replayed missed ones. Backpressure interacts with fan-out: one slow consumer in a 10,000-member channel must not stall delivery to the other 9,999, so per-connection queues with drop-or-disconnect policy are mandatory. Compression (permessage-deflate) saves bandwidth on text but costs CPU per message and has historically leaked secrets through compression side channels when attacker-controlled and secret data share a context.

Decision rules: plan 100k–200k connections per node with per-connection memory measured, not assumed, and provision for AZ loss plus 30% headroom. Set heartbeat to 25–30 seconds, below half the minimum NAT/LB idle timeout. Require clients to reconnect with full-jitter exponential backoff, base 1 second, cap 60 seconds, and enforce server-side connection rate limits per account and IP. Cap per-connection outbound queues at a fixed byte budget (for example 256 KB) and disconnect slow consumers past it. Drain gateways over at least 5 minutes during deploys. Alarm on registry write latency and handshake CPU separately from message throughput, since those saturate first in incidents.

### Sources
- [The WebSocket protocol, RFC 6455](https://datatracker.ietf.org/doc/html/rfc6455)
- [Redis Pub/Sub documentation](https://redis.io/docs/latest/develop/interact/pubsub/)## Cheat sheet
- Gateways hold sockets; app services stay stateless; registry/pub-sub routes.
- Budget per-connection memory/fds; 50k–200k connections/node is a sane plan.
- Heartbeats 20–60s, below NAT/LB idle timeouts.
- Jittered reconnect backoff prevents storms after deploys.
- Cap per-connection outbound queues; disconnect slow consumers.
- Provision for AZ loss, not just peak.

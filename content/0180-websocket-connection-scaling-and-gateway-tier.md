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

## Cheat sheet
- Gateways hold sockets; app services stay stateless; registry/pub-sub routes.
- Budget per-connection memory/fds; 50k–200k connections/node is a sane plan.
- Heartbeats 20–60s, below NAT/LB idle timeouts.
- Jittered reconnect backoff prevents storms after deploys.
- Cap per-connection outbound queues; disconnect slow consumers.
- Provision for AZ loss, not just peak.

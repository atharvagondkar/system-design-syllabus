---
title: WebSockets, SSE and long polling compared
group: 2 · Fundamentals
order: 24
---
# WebSockets, SSE and long polling compared

> 2.1 Networking & protocols · Priority P0

## Definition

Three patterns deliver server-initiated updates over HTTP-era infrastructure. **Long polling**: client requests, server holds the response until data exists or a timeout, client immediately re-requests. **Server-Sent Events (SSE)**: one long-lived HTTP response streaming text events server→client, with automatic reconnection and last-event-ID resume. **WebSockets**: a full-duplex framed connection (upgraded from HTTP) carrying messages both ways with low per-message overhead.

## Intuition

The choice hinges on directionality and connection economics. One-way feeds (notifications, live scores, log tails, LLM token streaming) fit SSE's simplicity. Bidirectional, high-frequency interaction (chat, collaborative editing, games) justifies WebSockets. Long polling survives where infrastructure (proxies, old clients) forbids long-lived connections, at the cost of request churn. All three shift the scaling problem from request rate to concurrent connection count — a different resource with different limits.

## Diagram

```text
WebSocket:  Client <==full-duplex frames==> Gateway (chat, games)
SSE:        Client <==server push stream=== Service (feeds, tickers)
Long poll:  Client --request held open----> Service
            Client <--response, re-poll----  (fallback, simple)
```

## How it works / Formal theory

Connection economics dominate design:

```text
concurrent connections = connected users (e.g. 5M)
per connection: socket + buffers + TLS state ~ 10-100 KB RAM (hypothetical)
5M x 50 KB = 250 GB aggregate -> fleet of gateway nodes, not one box
per node: 10k-100k+ connections feasible (fd limits, memory, heartbeat CPU)
heartbeats: ping every 20-30s keeps NAT/proxy mappings alive;
            5M clients / 25s = 200k pings/s aggregate to absorb
```

Architecture separates connection gateways (hold sockets, minimal logic) from application services: gateways register presence (user → gateway node) in a fast store; publishers route messages via pub/sub or direct gateway addressing.

```text
clients ==WS/SSE==> gateway fleet --presence--> Redis-like store
                        ^    |
              publish   |    v
   app services -> pub/sub / message bus -> gateways -> clients
```

Reconnect behaviour is a first-class design element: when a gateway dies or deploys, its clients reconnect simultaneously (reconnect storm). Mitigations: jittered exponential backoff on clients, connection draining during deploys, admission rate limiting at gateways, resumable sessions (last-seen sequence number, replay from a short buffer/log).

Protocol details: SSE is plain HTTP (works through most proxies, HTTP/2 multiplexes it, browser EventSource auto-reconnects; text-only, one-way, per-browser connection limits under HTTP/1.1). WebSockets need upgrade support through LBs/proxies, provide binary frames, ping/pong, but no built-in resume or acknowledgement — the application builds those. Long polling multiplies request rate: with 30 s hold and 1M clients, ~33k requests/s of pure churn even when idle.

## Worked example (hypothetical)

Hypothetical chat: 5M concurrent users, each receiving ~2 messages/minute average, sending similar. Messages: 5M × 2/60 ≈ 167k deliveries/s. Gateways at a hypothetical 50k connections/node → 100 nodes minimum, ~150 with AZ redundancy and headroom. Presence store: 5M entries, updated on connect/disconnect and heartbeat-lease expiry. Delivery path: sender's gateway → chat service (persist, sequence per conversation) → lookup recipient gateway → push frame; offline recipients get push notification plus sync on reconnect using last-seen sequence.

Contrast hypothetical live dashboard (one-way metrics, 100k viewers, update/2 s): SSE from edge/cacheable fan-out or simple polling with CDN caching may beat WebSockets on simplicity; no per-user state, identical payload for all viewers.

```text
chat (bidirectional, per-user): WebSockets + presence + replay
dashboard (one-way, broadcast): SSE or cached polling
notifications (one-way, per-user): SSE or WS if already present
```

## Comparisons & trade-offs

| Property | Long polling | SSE | WebSockets |
|---|---|---|---|
| Direction | Server→client (simulated) | Server→client | Full-duplex |
| Overhead | Request per cycle | One HTTP response | Framing, minimal |
| Resume | Client-managed | Last-Event-ID built in | Application-built |
| Proxy/LB friendliness | Highest | High | Needs upgrade support |
| Binary data | Via HTTP body | Text only (base64) | Native |
| Scaling unit | Request rate | Connections | Connections |

## Failure modes & traps

- **Reconnect storm**: gateway deploy drops 50k clients that retry instantly; jitter, drain, admission control.
- **Presence inconsistency**: stale user→gateway mappings deliver to dead nodes; leases with TTL and retry to store-and-forward.
- **No backpressure**: slow consumer buffers unboundedly; cap per-connection queues, drop or disconnect policy.
- **Heartbeat absence**: NAT/proxy idle timeouts silently kill connections; ping 20–30 s.
- **Stateful gateway logic**: business logic on connection nodes blocks deploys; keep gateways thin.

## Interview follow-ups

**Q: Chat vs notifications — same transport?**
A: Chat needs bidirectional low-latency: WebSockets. Notifications one-way: SSE suffices unless a WS already exists.

**Q: How many connections per node?**
A: Hypothetical 10k–100k+ depending on memory per socket, TLS, heartbeat rate; measure, and fleet-size with AZ headroom.

**Q: Message ordering over WebSockets?**
A: Per-conversation sequence numbers assigned by the service; clients detect gaps and request replay.

**Q: LB for WebSockets?**
A: L4 or L7 with upgrade support; long-lived connections unbalance during scaling — drain and cap connection age.

**Q: When is plain polling correct?**
A: Low update frequency, cacheable identical payloads, or hostile proxy environments; simplicity wins.

## Deeper mechanics

Scaling connection tiers has second-order effects worth stating. Load balancers and NAT gateways hold per-connection state too, so their connection tables and port allocations size the fleet alongside gateway memory; a NAT gateway exhausting ports presents as mysterious connection failures. TLS termination at gateways concentrates handshake CPU during reconnect storms, which is why session resumption and admission rate limiting matter more there than steady-state throughput. Message fan-out inside the tier needs care: broadcasting to a room of 100,000 members from one publisher is a fan-out problem identical to social feeds, solved by sharding rooms across gateways and using pub/sub trees rather than direct sends. Ordering guarantees should be scoped per conversation, not global, and delivery semantics stated honestly — at-most-once with client resync, or at-least-once with deduplication IDs. Finally, mobile clients on metered, lossy networks need payload discipline: compact frames, batched presence updates, and tolerance for long background disconnections with efficient catch-up sync on return.

## Deep dive — derivations, edge cases and decision rules

### Connections are the scarce resource

Request-response systems scale with requests per second; push systems scale with concurrent connections, and the arithmetic is different. If $U$ users are connected and each connection costs $m$ bytes across socket buffers, TLS state, and application bookkeeping, gateway memory is $U \times m$ before any message flows. Heartbeats add a steady tax: with ping interval $h$ seconds, the fleet absorbs $U/h$ pings per second forever, and each ping also wakes mobile radios, which is why heartbeat intervals are a battery decision as much as a networking one. Message load is separate again: if each user receives $r$ messages per second of average size $s$, egress bandwidth is

$$
B = U \times r \times s, \qquad \text{deliveries/s} = U \times r
$$

and fan-out multiplies inside the tier: a room with $k$ members turns one published message into $k$ deliveries, so a single large room can exceed the message load of the rest of the system combined. Long polling converts the connection problem back into a request problem: with hold time $H$ and $U$ clients, idle churn alone is $U/H$ requests per second, each carrying full HTTP headers and authentication. SSE keeps one HTTP response open per client and inherits HTTP semantics — proxies, HTTP/2 multiplexing, automatic reconnection with Last-Event-ID — but is text-only and one-way. WebSockets remove per-message HTTP overhead and allow binary frames both ways, but provide no acknowledgement, ordering, or resume; those become application protocol.

### Second worked example (hypothetical): sensitivity across transports

Hypothetical: 2 million concurrent clients watch a live-scores feed updated every 5 seconds, payload 300 bytes. As SSE or WebSocket push, deliveries are $2{,}000{,}000 / 5 = 400{,}000$ messages per second and egress is $400{,}000 \times 300 \approx 120$ MB/s, about 1 Gbit/s — significant but routine for an edge fleet, and identical payloads mean much of it can be fanned out near clients. As naive polling every 5 seconds, the same load arrives as 400,000 HTTP requests per second, each with headers and auth checks, most returning unchanged data; adding CDN caching with a 2-second TTL collapses origin load but not edge request rate. As long polling with a 25-second hold, idle churn is $2{,}000{,}000/25 = 80{,}000$ requests per second even between updates. Sensitivity: halving the update interval doubles push bandwidth but leaves connection count unchanged, while doubling users doubles everything. The transport choice is therefore decided by which quantity grows — connections, update rate, or payload — and by whether payloads are identical (cacheable broadcast) or per-user (uncacheable unicast).

### Edge cases and failure analysis

The defining failure is the reconnect storm: a gateway holding 60,000 connections dies or deploys, and if clients retry within the same second the fleet faces 60,000 simultaneous TLS handshakes plus presence writes, easily cascading. Jittered exponential backoff, connection draining, and admission rate limits are structural requirements, not polish. Slow consumers are the second: a client on a stalled network lets its per-connection send queue grow, so queues must be capped with an explicit policy — drop intermediate updates for feeds, disconnect for chat — because unbounded buffering converts one bad client into gateway memory exhaustion. Presence data goes stale when gateways die without deregistering, so user-to-gateway mappings need leases with TTLs and delivery must tolerate a dead mapping by falling back to store-and-forward. NAT and proxy idle timeouts silently kill quiet connections, which heartbeats exist to prevent, but overly aggressive heartbeats drain batteries and inflate the $U/h$ tax. Ordering across reconnects needs per-conversation sequence numbers and a replay window; without them, clients either miss messages or render duplicates.

### Decision rules

- One-way server-to-client updates: choose SSE unless you need binary payloads or already run WebSockets for the same client.
- Bidirectional, high-frequency interaction (chat, collaboration, games): choose WebSockets and budget for building resume, acknowledgement, and ordering yourself.
- Identical payload for many viewers: prefer cacheable polling or edge fan-out over per-user connections; do not hold 2 million sockets to send everyone the same bytes.
- Size gateways by connections times per-connection memory plus heartbeat rate, with headroom to absorb one node's full reconnect load.
- Cap every per-connection queue and define the slow-consumer policy before launch; unbounded queues are a memory outage waiting for a bad network.
- Require jittered backoff, draining, and admission limits in the client contract; test by killing a loaded gateway.

### Sources

- [RFC 6455: The WebSocket Protocol](https://www.rfc-editor.org/rfc/rfc6455)
- [WHATWG HTML Standard: Server-Sent Events](https://html.spec.whatwg.org/multipage/server-sent-events.html)

## Cheat sheet

- SSE: one-way stream, auto-reconnect, Last-Event-ID; WS: full-duplex, app-built resume.
- Scaling unit = concurrent connections + heartbeat rate, not QPS.
- Thin gateway fleet + presence store + pub/sub routing.
- Design reconnect: jittered backoff, draining, admission limits, replay buffer.
- Per-connection queue caps and slow-consumer policy are mandatory.

---
title: Client–server model and request lifecycle
group: 2 · Fundamentals
order: 19
---
# Client–server model and request lifecycle

> 2.1 Networking & protocols · Priority P0

## Definition

The client–server model splits a system into clients that initiate requests (browsers, mobile apps, other services) and servers that listen, process and respond. A request lifecycle is the full path of one interaction: DNS resolution, TCP connection, TLS handshake, HTTP request, load balancing, application processing, data access, response serialisation, and client rendering — each hop adding latency and a failure opportunity.

## Intuition

Every distributed system is this lifecycle repeated with variations. Knowing where time goes and where failures hide at each hop lets you place caches, timeouts and retries correctly instead of guessing. A "slow API" might be DNS, a fresh TLS handshake per request, connection-pool exhaustion, a chatty ORM issuing 200 queries, or a 5 MB response on a mobile link — each with a different fix, all invisible if the lifecycle is treated as a black box.

## Diagram

```text
Client
  |  DNS lookup -> IP
  v
TCP handshake (1 RTT) -> TLS 1.3 (1 RTT) -> HTTP request
  |                                            |
  v                                            v
Server: LB -> app -> cache/DB -> response (keep-alive reuse)
  |
  v
Client renders; connection reused for next request
```

## How it works / Formal theory

Lifecycle stages with typical costs (same-region, warm vs cold):

```text
1. DNS lookup        cached ~0 ms; cold 10-100+ ms (recursive resolution)
2. TCP handshake     1 RTT (SYN, SYN-ACK, ACK); same-region ~20-60 ms mobile
3. TLS 1.3 handshake 1 RTT (0-RTT resumption possible, replay caveats)
4. HTTP request      headers+body; server queueing + processing
5. App -> data tier  cache ~0.5-1 ms; DB query ~1-10 ms indexed
6. Response          serialisation + transfer: bytes / bandwidth
7. Client render     parse, layout, JS execution; often dominates perceived time
```

Connection reuse changes everything: HTTP keep-alive amortises stages 2–3 across many requests, which is why connection pooling and HTTP/2 multiplexing exist. Cold-start cost for a mobile client on a 60 ms RTT network is ~3 RTT ≈ 180 ms before the first byte of application data — the argument for edge termination, session resumption and preconnect hints.

Client types shape the model: browsers are untrusted and heterogeneous; mobile clients face lossy networks, backgrounding and app-version lag (old clients must keep working — API versioning); service-to-service clients are trusted, homogeneous and latency-sensitive, favouring gRPC and connection pools.

Statelessness at the server tier is what makes the model scale: any server can handle any request because session state lives in a shared store or token, so load balancers need no affinity and instances are disposable. The request lifecycle is also where cross-cutting concerns attach: authentication at the gateway, rate limiting before expensive work, request IDs propagated for tracing, deadlines propagated so downstream work stops when the client has given up.

Timeout arithmetic across the lifecycle:

```text
client timeout > LB timeout > service deadline > DB query timeout
(each layer must give up before its caller, or work continues for nobody)
retry budget: total attempts x per-attempt timeout <= client deadline
```

## Worked example (hypothetical)

Hypothetical mobile feed request, p99 budget 800 ms to first content. Cold start: DNS 40 ms, TCP 60 ms, TLS 60 ms, request+server 120 ms (gateway 5, service 15, cache/DB 30, serialisation 10, queueing at peak 60), transfer 200 KB at effective 5 Mbps ≈ 320 ms, render 150 ms. Total ≈ 750 ms — inside budget, but transfer and handshakes dominate, not server code. Optimisations in impact order: compress and paginate payload (200 KB → 60 KB saves ~225 ms), connection reuse/preconnect (saves ~120 ms on subsequent requests), CDN for media, then server tuning. A team optimising the 30 ms database query first would gain almost nothing users can feel.

```text
client --DNS/TCP/TLS--> edge/LB -> gateway -> service -> cache/DB
   ^                                                      |
   '---------------- response (compressed) ---------------'
```

## Comparisons & trade-offs

| Model variant | Strength | Weakness |
|---|---|---|
| Thin client, server-rendered | Simple clients, consistent logic | Round trip per interaction |
| Thick client (SPA/mobile) | Responsive UI, offline cache | Versioning, duplicated logic |
| Service-to-service RPC | Low latency, typed contracts | Coupling, cascading failure risk |
| Edge-computed responses | Near-user latency | Limited data access, consistency |

## Failure modes & traps

- **Timeout inversion**: DB timeout longer than client timeout; servers burn resources on abandoned requests.
- **Retry without deadline**: retries multiply load during outages (retry storm) and exceed user patience.
- **Chatty lifecycle**: client makes 30 sequential calls to render one screen; aggregate (BFF) or parallelise.
- **Ignoring render/transfer**: server p99 looks fine while users wait on payload and JS.
- **Assuming trusted clients**: validation, auth and rate limits must be server-side regardless of client behaviour.

## Interview follow-ups

**Q: Why is the first request slower than subsequent ones?**
A: DNS, TCP and TLS setup plus cold caches; keep-alive, resumption and preconnect amortise them.

**Q: Where do you put authentication in the lifecycle?**
A: Gateway validates identity; service authorises against the resource. Reject early, before expensive work.

**Q: Client disconnects mid-request — server behaviour?**
A: Propagate cancellation/deadline downstream; stop DB work; make writes idempotent for the retry.

**Q: How does the lifecycle differ for WebSockets?**
A: One long-lived connection, server-initiated messages, heartbeat and reconnect logic replace per-request setup.

**Q: Which hop would you instrument first?**
A: End-to-end tracing with per-hop timing; optimise the dominant segment, usually not the database.

## Deep dive — derivations, edge cases and decision rules

The lifecycle's cost structure follows from round trips and bytes. A cold connection pays DNS (often cached), one round trip for TCP, one for TLS 1.3, then the request itself; time to first byte is therefore approximately $T_{\text{TTFB}} \approx k \cdot \text{RTT} + T_{\text{server}}$ with $k$ between 2 and 4 depending on caching and resumption, before any application logic runs. Transfer adds $\frac{\text{bytes}}{\text{bandwidth}}$, but bandwidth is not constant at small sizes: TCP slow start limits the first round trips to an initial congestion window of roughly 10 segments (about 14.6 KB), so a 200 KB response on a 60 ms RTT path needs several window doublings — 14.6, 29, 58, 117 KB cumulative — taking around four round trips even on a fast link. This derivation explains two practical rules at once: why keeping responses under roughly 14 KB makes them single-round-trip fast, and why connection reuse, which preserves the grown congestion window, beats per-request connections by more than handshake time alone.

$$T_{\text{response}} \approx k \cdot \text{RTT} + T_{\text{server}} + \max\left(\frac{\text{bytes}}{B}, \ \text{RTT} \times \left\lceil \log_2 \frac{\text{bytes}}{\text{IW}} \right\rceil \right)$$

Server-side, Little's law ties concurrency to latency: $L = \lambda W$, so a service handling 10,000 QPS at 50 ms mean latency holds 500 requests in flight, sizing thread pools, connection pools, and memory. If a downstream dependency slows from 10 ms to 200 ms, in-flight requests toward it multiply twentyfold at constant throughput, which is the mechanism behind pool exhaustion during slow-dependency incidents — the lifecycle view predicts the cascade before it happens. Deadline propagation bounds the damage: each hop's timeout must be strictly less than its caller's remaining budget, and retries must fit inside that budget, otherwise work continues for clients who have already left.

**Second worked example (hypothetical).** Take a hypothetical API client in Mumbai calling a service in Singapore, RTT 55 ms, fetching a 120 KB JSON payload over a fresh connection each time. Cold cost: DNS cached, TCP 55 ms, TLS 55 ms, request and server processing 40 ms, transfer: slow start needs about three to four round trips (165–220 ms) despite ample bandwidth, giving roughly 315–370 ms total. Three interventions compared: connection pooling removes 110 ms of handshake and preserves the congestion window, cutting transfer to near one round trip, for a total near 150 ms. Compressing the payload to 30 KB on the cold path saves perhaps two round trips of slow start, about 110 ms. Moving termination to an edge point of presence 10 ms away cuts every RTT term by 45 ms, saving roughly 180–270 ms across handshakes and slow start — the largest win, because RTT multiplies through the whole lifecycle. Sensitivity: on a same-region path with 2 ms RTT, all three interventions are noise and server processing dominates; the lifecycle decomposition tells you which regime you are in before you optimise.

Edge cases cluster at the boundaries. Clients behind carrier-grade NAT share IP addresses, so per-IP rate limiting punishes strangers together. Mobile clients vanish mid-request — tunnels, backgrounding, OS kills — so servers must tolerate abandoned work and clients must retry idempotently, since a timeout cannot distinguish "not executed" from "executed, response lost". Clock skew breaks token expiry checks at the margins. Long-lived connections invert the model: WebSockets and gRPC streams amortise setup completely but add heartbeat, reconnect-storm, and load-balancer draining concerns, and a fleet restart can synchronise thousands of reconnects into a self-inflicted denial of service unless jittered. HTTP/2 multiplexing removes head-of-line blocking at the HTTP layer while TCP still imposes it at the byte-stream layer, which is precisely the gap QUIC's independent streams address.

Decision rules: decompose latency into RTT terms, server terms, and transfer terms before optimising anything, and attack the largest. Reuse connections everywhere; treat a fresh handshake per request as a bug outside one-shot clients. Nest timeouts strictly and budget retries inside the caller's deadline. Keep payloads small enough to respect slow start, or accept and state the round-trip cost. Propagate request IDs and deadlines across every hop so the lifecycle is observable end to end, not per-component.

### Sources

- RFC 9110, HTTP Semantics: https://www.rfc-editor.org/rfc/rfc9110.html
- RFC 8446, The Transport Layer Security (TLS) Protocol Version 1.3: https://www.rfc-editor.org/rfc/rfc8446.html

## Cheat sheet

- Lifecycle: DNS → TCP (1 RTT) → TLS 1.3 (1 RTT) → request → data → response → render.
- Cold mobile start ≈ 3 RTT before app data; reuse connections.
- Timeouts nest: client > LB > service > DB; retries fit inside deadline.
- Stateless servers enable LB freedom and disposable instances.
- Optimise dominant hop: often transfer/render/handshakes, not SQL.

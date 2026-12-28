---
title: L4 vs L7 load balancing
group: 3 · Load balancing & traffic
order: 43
---

# L4 vs L7 load balancing

## Definition

A Layer 4 load balancer forwards traffic based on transport-layer information — IP addresses and TCP/UDP ports — without inspecting the application payload; it typically passes connections through (often with NAT or direct server return) so TLS terminates at the backend. A Layer 7 load balancer terminates the connection, parses HTTP/gRPC, and routes on host, path, headers, cookies, or method, enabling content-based routing, header manipulation, retries, and per-request load balancing. The OSI layer number is really a statement about how much the balancer understands and therefore what it can decide.

## Intuition

L4 is a mail sorting office that reads only the postcode: extremely fast, protocol-agnostic, and blind to contents. L7 opens the envelope, reads the letter, and can send invoices to accounts and complaints to support — but opening every letter costs CPU, adds a hop where TLS is terminated and re-established, and makes the balancer part of the application's failure and security surface. Many production stacks use both: L4 at the edge for raw scale and anycast, L7 behind it for HTTP intelligence.

## Diagram

```text
L4: Client --TCP/UDP packets--> NLB/IPVS --> Backend (TLS passthrough)
    sees IP:port only; any protocol; connection pinned to one backend
L7: Client --HTTP/gRPC--> ALB/Envoy --> route by path/header/method
    terminates TLS; WAF, canary, per-key limits; more CPU per request
```

## How it works / Formal theory

Performance and connection behaviour differ sharply. An L4 balancer (AWS NLB, IPVS, Maglev) forwards packets or splices connections with minimal per-byte cost, preserves the client source IP more easily, and handles any TCP/UDP protocol including databases and game traffic; a single connection, however, is pinned to one backend, so long-lived connections (WebSockets, gRPC streams, HTTP/2 multiplexing) can badly imbalance load. An L7 balancer (ALB, Envoy, NGINX, HAProxy in HTTP mode) terminates client connections and maintains its own backend pool, so each request can go to a different backend, slow backends can be avoided per-request, and health can be judged from HTTP status codes rather than mere TCP acceptance.

Capacity maths: TLS termination dominates L7 cost. A hypothetical edge handling 50,000 new TLS connections/s with full handshakes spends most CPU on asymmetric crypto unless session resumption/TLS 1.3 0-RTT and hardware acceleration are used; the same traffic through L4 passthrough costs little more than packet forwarding, pushing TLS cost to backends that may already have certificates and capacity. Conversely, L7 connection pooling reduces backend connection count: 100,000 client connections can map to a few hundred pooled backend connections, protecting backends from connection storms and file-descriptor exhaustion.

Feature placement follows from visibility. Only L7 can do path-based routing to microservices, canary by header, WAF inspection, rate limiting per API key, or gRPC method routing. Only L4 (or L7 with passthrough modes) cleanly handles non-HTTP protocols, client-certificate authentication end-to-end (mTLS where the backend must see the client cert), and protocols that embed IP addresses. Health checking, draining, and observability also differ: L7 sees status codes and latency per route; L4 sees bytes and connection counts, which is less signal but also less that can break.

```text
composite path: client -> L4 (anycast, passthrough) -> L7 (HTTP routing) -> backends
L7 backend connections ≈ pooled, independent of client connection count
L4 imbalance risk ∝ connection lifetime x per-connection load variance
```

```text
Client ──▶ L4 (NLB/IPVS, anycast) ──▶ L7 fleet (Envoy/ALB) ──▶ service A / B / C by path+header
                                      └── TLS terminated here; per-request balancing
```

## Worked example

Hypothetical: a gRPC service runs 20 backends behind an L4 balancer. Clients hold long-lived HTTP/2 connections, each multiplexing many RPCs. After a deploy, new connections land evenly but old connections stay pinned; three backends that received early heavy clients run at 90% CPU while others idle at 30%, and p99 latency triples despite average utilisation of 50%. Moving balancing to L7 (or client-side load balancing with per-RPC picks, as gRPC supports) lets each RPC choose the least-loaded backend; the same fleet then holds p99 flat through deploys. The cost is TLS termination and HTTP/2 parsing at the proxy tier — roughly one proxy core per few thousand RPC/s in this hypothetical — which is cheap insurance against imbalance.

## Comparisons & trade-offs

| Dimension | L4 | L7 |
|---|---|---|
| Decision inputs | IP/port, connection | Host, path, headers, cookies, method |
| TLS | Passthrough to backend | Terminated (usually re-encrypted) |
| Balancing unit | Connection | Request/RPC |
| Protocols | Any TCP/UDP | HTTP/gRPC/WebSocket aware |
| Cost per byte | Minimal | Parsing + crypto + copying |
| Client IP | Preserved or PROXY protocol | X-Forwarded-For / PROXY protocol |
| Typical products | NLB, IPVS, Maglev | ALB, Envoy, NGINX, HAProxy |

## Failure modes & traps

- Balancing long-lived HTTP/2 or WebSocket connections at L4 only, then wondering why backends are unevenly loaded.
- Terminating TLS at L7 without re-encrypting to backends, silently downgrading the security posture compliance assumed.
- Trusting X-Forwarded-For from the internet: clients can spoof it unless the edge strips and rewrites the header.
- Forgetting that L7 retries can duplicate non-idempotent requests; retry only idempotent methods or with idempotency keys.
- Health-checking at TCP level for an HTTP service that accepts connections but returns 500s — L4 sees healthy, users see errors.

## Interview follow-ups

**Q: When is L4 alone the right answer?**

Non-HTTP protocols, end-to-end mTLS, extreme connection rates, or when backends must see client IPs natively — databases, MQTT, game servers, and the anycast edge tier in front of L7 fleets.

**Q: Why do large systems stack L4 in front of L7?**

L4 gives anycast reachability, DDoS absorption, and cheap packet forwarding at global scale; L7 behind it gives HTTP routing and policy. Each tier does what it is cheapest at.

**Q: How does HTTP/2 change load balancing?**

Multiplexing means one connection carries many requests, so connection-level balancing no longer spreads load. You need per-request balancing at L7 or client-side balancing with backend load signals.

**Q: What breaks when TLS terminates at the balancer?**

Client-certificate identity, end-to-end encryption guarantees, and sometimes SNI-based routing assumptions. Mitigate with re-encryption, forwarding verified identity headers, and treating the balancer as a trusted security boundary.

**Q: L7 balancer latency overhead — how much?**

Typically sub-millisecond to a few milliseconds added when pooled connections are reused; dominated by TLS handshake if backend connections churn. Measure it, and keep pools warm with enough idle connections.

## Deep dive — derivations, edge cases and decision rules

The capacity difference between the layers can be derived from where per-connection and per-request costs land. An L4 forwarder spends roughly constant work per packet or per flow: a hash or table lookup, address rewriting or encapsulation, and checksum handling. Its cost therefore scales with packets per second and new flows per second, and it can be pushed into kernel fast paths or dedicated hardware. An L7 proxy additionally terminates TLS, parses headers, applies policy, selects a backend per request, and copies bodies between two connection legs. Its CPU per request is closer to a small application server than to a router, and its memory scales with concurrent streams and buffered bytes. The benefit bought with that CPU is decision quality: routing can use the request itself, and balancing granularity drops from the connection to the request.

$$\text{L7 cores} \approx \frac{\lambda_{req} \times c_{parse+policy} + \lambda_{conn} \times c_{TLS}}{1 - u_{target}}$$

Connection arithmetic cuts the other way. With $C$ client connections spread over $B$ backends at L4, each backend holds about $C/B$ sockets and inherits whatever load those particular clients generate; variance in per-connection demand becomes variance in backend load, and no rebalancing occurs until connections close. At L7, client connections terminate at the proxy tier and backend connections are pooled, so backend socket count depends on concurrency and pool configuration rather than on the raw client count. That pooling is also a risk concentrator: a proxy that multiplexes many clients onto few backend connections must handle head-of-line effects, per-request timeouts, and fair queueing itself, or one slow response stream can stall unrelated requests sharing the connection.

**Hypothetical sensitivity analysis.** Take 60,000 long-lived HTTP/2 client connections, each averaging 2 requests per second, spread over 30 backends. Average load is 4,000 requests per second per backend, which sounds comfortable. But if the busiest 1% of connections generate 30% of requests, random connection placement gives each backend a different share of those heavy connections; a backend unlucky enough to hold twice the average heavy-connection load can saturate while fleet utilisation sits near 55%. Moving to per-request L7 balancing fixes the placement problem, at a hypothetical cost of 0.15 ms of proxy CPU per request: at 120,000 requests per second that is 18 core-seconds per second, or roughly 24 cores at 75% target utilisation, before TLS handshakes. If connection churn rises to 20,000 new TLS connections per second and full handshakes dominate, the proxy tier must scale on handshake rate instead, and session resumption rate becomes the sensitivity that matters. The same fleet behind L4 passthrough avoids that proxy CPU but pays in imbalance and in losing header-based routing.

Edge cases follow from visibility. L4 cannot retry a failed request, shed load by API key, or route a canary by header, because it never sees the request; L7 cannot transparently carry protocols it does not parse, and terminating TLS breaks end-to-end client-certificate identity unless identity is re-asserted in a trustworthy header. Source-IP preservation differs: NAT-based L4 hides the client unless direct server return or the PROXY protocol is used, while L7 forwarding headers are spoofable if the edge does not strip client-supplied values. UDP and QUIC add flow-migration questions at L4, and WebSocket upgrades convert an L7-balanced request into a pinned connection, quietly reverting the balancing unit.

Decision rules: choose L4 when the protocol is not HTTP, when end-to-end encryption or client certificates must reach the backend, or when packet rate dwarfs request intelligence needs. Choose L7 when routing, policy, or per-request balance is the requirement, and budget proxy CPU from measured per-request and per-handshake costs rather than from bandwidth alone. Stack them when both sets of requirements appear, with anycast L4 absorbing reachability and volumetric attacks in front of an L7 fleet. Whichever layer is chosen, verify where TLS terminates, how client identity is conveyed, and what the balancing unit is for the longest-lived connection type in the system.

### Sources

- [AWS Network Load Balancer introduction](https://docs.aws.amazon.com/elasticloadbalancing/latest/network/introduction.html)
- [AWS Application Load Balancer introduction](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/introduction.html)

## Cheat sheet

- L4: IP/port forwarding, any protocol, connection-pinned, TLS passthrough.
- L7: HTTP-aware, per-request routing, TLS termination, richer health signals.
- Long-lived multiplexed connections demand L7 or client-side per-request balancing.
- Common stack: anycast L4 edge → L7 fleet → services.
- Watch X-Forwarded-For spoofing, retry duplication, and unencrypted backend hops.

---
title: HTTP/1.1 vs HTTP/2 vs HTTP/3 (QUIC)
group: 2 · Fundamentals
order: 22
---
# HTTP/1.1 vs HTTP/2 vs HTTP/3 (QUIC)

> 2.1 Networking & protocols · Priority P1

## Definition

HTTP/1.1 is a text protocol with one outstanding request per connection (keep-alive reuses connections; pipelining largely failed in practice). HTTP/2 is a binary framing layer over TCP with multiplexed streams, header compression (HPACK) and server push (now largely deprecated). HTTP/3 carries the same semantics over QUIC, a UDP-based transport with per-stream reliability, integrated TLS 1.3, and connection migration.

## Intuition

Each generation attacks the previous one's head-of-line blocking. HTTP/1.1 blocks at the request level, so browsers historically opened around six connections per host (exact limits vary by browser). HTTP/2 multiplexes streams over one connection but inherits TCP's byte-stream ordering: one lost packet stalls all streams. HTTP/3 moves multiplexing into the transport so loss stalls only its own stream — decisive on lossy mobile networks, marginal on clean datacentre links.

## Diagram

```text
HTTP/1.1: conn1:[req1][req2]  conn2:[req3] ... ~6 conns/host
HTTP/2:   one TCP conn: stream1|stream2|stream3 multiplexed
          one lost packet stalls all streams (TCP HOL)
HTTP/3:   QUIC/UDP: stream1|stream2|stream3 independent under loss
          TLS 1.3 integrated, 1 RTT, 0-RTT resumption
```

## How it works / Formal theory

Key mechanisms:

```text
HTTP/1.1: text headers repeated per request (cookies!); 1 req/connection
          in flight; workarounds: domain sharding, sprite sheets, bundling
HTTP/2:   binary frames; streams multiplexed; HPACK header compression
          (dynamic table, Huffman); flow control per stream + connection;
          prioritisation signals; one TCP connection per origin
HTTP/3:   QUIC over UDP; streams independent under loss; QPACK headers;
          TLS 1.3 integrated: 1 RTT handshake, 0-RTT resumption;
          connection IDs allow migration across IP changes (Wi-Fi->LTE)
```

Latency arithmetic (hypothetical mobile, 60 ms RTT): HTTP/1.1 cold: TCP 60 + TLS 60 + request 60 = 180 ms to first byte, and 30 assets over 6 connections ≈ 5 sequential rounds. HTTP/2: same setup, all assets multiplexed, ~1–2 rounds after setup. HTTP/3: QUIC handshake 60 ms total (transport+TLS), 0-RTT for returning clients, no cross-stream stall on loss.

Costs: HTTP/2/3 concentrate load on fewer connections — load balancers see less even distribution (one connection pins to one backend; long-lived connections unbalance fleets during deploys). QUIC encryption hides transport headers from middleboxes (a feature for evolvability, a problem for some network management) and UDP may be throttled or blocked on some networks, requiring fallback to TCP.

Server push in HTTP/2 mostly failed (cache-unaware, wasted bytes) and is deprecated in major browsers; preload hints replaced it. Prioritisation was underspecified in HTTP/2 and reworked via extensible priorities.

## Worked example (hypothetical)

Hypothetical news page: 60 assets, 2 MB total, mobile 4G, RTT 70 ms, packet loss 2%. HTTP/1.1 with 6 connections: setup per connection amortised, but 10 rounds of requests; header overhead with 2 KB cookies × 60 requests = 120 KB of repeated headers. HTTP/2: one connection, HPACK cuts headers to a small fraction, assets stream in parallel; but at 2% loss, TCP retransmissions stall all streams repeatedly — tail latency suffers. HTTP/3: loss stalls only affected streams, 0-RTT resumption for repeat visits, connection survives network switch. Expected ordering on this network: H3 fastest, H2 next, H1.1 slowest; on a lossless LAN all three are close and server processing dominates.

```text
H1.1: conn1: req req req...  conn2: req req...  (6 parallel lanes)
H2:   one TCP conn: streams interleaved; 1 lost packet stalls all
H3:   QUIC: streams interleaved; loss stalls only its stream
```

## Comparisons & trade-offs

| Property | HTTP/1.1 | HTTP/2 | HTTP/3 |
|---|---|---|---|
| Transport | TCP | TCP | QUIC/UDP |
| Multiplexing | No (6 conns) | Streams, HOL at TCP | Streams, no cross-HOL |
| Header compression | None | HPACK | QPACK |
| Setup RTTs | TCP+TLS = 2 | 2 | 1 (0 resumed) |
| Connection migration | No | No | Yes |
| LB friendliness | High | Lower | Lower |

## Failure modes & traps

- **Assuming HTTP/2 always faster**: on lossy links single-connection HOL can make it slower than H1.1's parallelism.
- **Long-lived connection imbalance**: deploys and autoscaling don't rebalance pinned H2/H3 connections; set max connection age/requests.
- **UDP blocked/throttled**: H3 needs graceful fallback (Alt-Svc discovery, happy-eyeballs style racing).
- **gRPC over H1.1 assumptions**: gRPC requires HTTP/2 framing; proxies must translate for browsers (gRPC-Web).
- **Push waste**: server push without cache awareness burns bandwidth; prefer preload.

## Interview follow-ups

**Q: Why did domain sharding die with HTTP/2?**
A: Sharding existed to get more H1.1 connections; multiplexing removes the need and sharding now hurts prioritisation/compression.

**Q: HTTP/3 benefit inside the datacentre?**
A: Small — low loss, low RTT; benefit concentrates on mobile/last-mile. Many run H2 internally, H3 at edge.

**Q: How does a client discover HTTP/3 support?**
A: Alt-Svc header or DNS HTTPS records; first connection may be H2, subsequent H3.

**Q: 0-RTT risk?**
A: Replay: early data can be replayed, so only idempotent requests should use 0-RTT.

**Q: Flow control in HTTP/2 — why two levels?**
A: Per-stream windows stop one stream starving others; connection window bounds total buffering.

## Deeper mechanics

Operational details differentiate the versions in production. HTTP/2's single connection per origin concentrates TLS and flow-control state, so proxies must handle stream resets, priority churn and flow-control window tuning; badly tuned windows throttle large downloads despite fast links. HTTP/3 shifts CPU cost: QUIC encryption and ACK processing in user space can consume more CPU per byte than kernel TCP with offloads, though hardware and kernel improvements keep narrowing the gap; at CDN scale this is a real fleet-sizing input. Observability also changes — encrypted QUIC headers limit passive network measurement, pushing diagnostics to endpoints and qlog-style tooling. For API design, semantics are unchanged across versions: methods, status codes and caching headers mean the same thing, which is precisely why the transport can evolve underneath. In interviews, the crisp summary is that HTTP/2 multiplexed requests, HTTP/3 multiplexed loss recovery, and the benefits concentrate where networks are lossy and round trips are long.

## Cheat sheet

- H1.1: 1 req/conn, text headers; H2: multiplexed streams + HPACK over TCP.
- H2 inherits TCP HOL blocking; H3/QUIC removes cross-stream stalls.
- QUIC: UDP, TLS 1.3 integrated, 1 RTT (0 resumed), connection migration.
- Wins concentrate on lossy/mobile links; datacentre gains are modest.
- Watch LB imbalance from long-lived connections; cap connection lifetime.

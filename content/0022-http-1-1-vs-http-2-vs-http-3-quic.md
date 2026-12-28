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

## Deep dive — derivations, edge cases and decision rules

### Round trips, not bytes, set the floor

A useful model for page or API latency separates setup round trips, request round trips, and transfer time. For $n$ objects of total size $S$ over bandwidth $B$ with round-trip time $R$,

$$
T \approx T_{\text{setup}} + kR + \frac{S}{B}
$$

where $k$ counts sequential request rounds. HTTP/1.1 attacks neither term well: $k$ is roughly $\lceil n / c \rceil$ for $c$ parallel connections (about six per host in browsers), and every request repeats headers, inflating $S$. If average header size is $h$ and compression is absent, header bytes alone are $n h$; with 2 KiB of cookies and $n = 60$ that is 120 KiB before any payload. HTTP/2 reduces $k$ toward one by multiplexing streams and shrinks $h$ through HPACK's dynamic table, where a repeated header costs an index of a byte or two instead of its full text. The catch is that HTTP/2 streams share one TCP byte stream, so the loss behaviour of the connection, not the stream, sets the tail. With packet loss probability $p$ and $m$ packets in flight, the probability that some loss stalls all streams in that window is $1-(1-p)^m$; at $p = 0.02$ and $m = 50$ this exceeds 63%, so stalls are routine, not exceptional, on such a path.

HTTP/3 moves stream multiplexing into QUIC, where each stream has its own flow control and loss recovery: a lost packet delays only the stream(s) whose data it carried. QUIC also folds the TLS 1.3 handshake into the transport handshake, so setup drops from two round trips (TCP plus TLS) to one, and zero with session resumption tickets. Connection IDs decouple the connection from the IP address, so switching networks keeps streams alive. QUIC's costs move elsewhere: user-space implementations burn more CPU per byte than kernel TCP with offloads, and some middleboxes throttle UDP, forcing fallback.

### Second worked example (hypothetical): sensitivity to RTT and loss

Hypothetical: an API client fetches 24 small resources, each 8 KiB, over a 20 Mbit/s link. Transfer time is $24 \times 8 \times 8 / 20{,}000 \approx 77$ ms regardless of protocol. At $R = 80$ ms, HTTP/1.1 with six connections needs four request rounds after a two-round setup: roughly $2R + 4R + 77 \approx 557$ ms. HTTP/2 needs setup plus about one round: $2R + R + 77 \approx 317$ ms. HTTP/3 with resumption needs about one round total: $R + 77 \approx 157$ ms. Now vary the inputs. Halving $R$ to 40 ms compresses the gaps (HTTP/1.1 about 317 ms, HTTP/3 about 117 ms); on a datacentre path with $R = 1$ ms all three sit near the 77 ms transfer floor and protocol choice barely matters. Adding 2% loss instead hurts HTTP/2 disproportionately, because each loss freezes every stream for at least a retransmission round trip, while HTTP/3 freezes only affected streams and HTTP/1.1's six connections lose only one lane at a time. Sensitivity conclusion: HTTP/3's advantage grows with $R$ and $p$; it is a last-mile optimisation, not a datacentre one.

### Edge cases and failure analysis

Flow-control windows are the silent HTTP/2/3 throttle: a stream window smaller than the bandwidth-delay product caps that stream's throughput at $\text{window}/R$, exactly as with TCP, and default windows (often 64 KiB initially) are far below the BDP of a fast long path, so large downloads crawl until windows auto-tune. Long-lived multiplexed connections also break load-balancer assumptions: one connection pins to one backend, so deploys and autoscaling leave old backends hot and new ones idle unless clients cap connection age or servers send GOAWAY to drain. Prioritisation failures show up as a large low-priority download starving small critical requests sharing the connection. For HTTP/3 specifically, 0-RTT early data is replayable, so non-idempotent requests must not ride it; UDP blocking requires racing or fallback logic; and encrypted transport headers remove passive measurement that network teams may depend on.

### Decision rules

- Serve HTTP/3 at the edge when clients are mobile or intercontinental ($R$ above roughly 50 ms or measurable loss); expect little inside one datacentre.
- Keep HTTP/2 for internal service traffic, but cap connection lifetime and balance at layer 7 so fleets rebalance during deploys.
- Tune stream and connection flow-control windows to at least the path BDP for bulk-transfer endpoints; verify with a single-stream download test.
- Never send non-idempotent requests as 0-RTT early data; restrict early data to safe, replayable requests.
- Retire domain sharding, spriting and bundling-for-connections once HTTP/2 is on; they now hurt prioritisation and compression.
- Always keep a TCP fallback path for HTTP/3 and measure fallback rate, since some networks degrade UDP.

### Sources

- [RFC 9114: HTTP/3](https://www.rfc-editor.org/rfc/rfc9114)
- [RFC 9000: QUIC, A UDP-Based Multiplexed and Secure Transport](https://www.rfc-editor.org/rfc/rfc9000)

## Cheat sheet

- H1.1: 1 req/conn, text headers; H2: multiplexed streams + HPACK over TCP.
- H2 inherits TCP HOL blocking; H3/QUIC removes cross-stream stalls.
- QUIC: UDP, TLS 1.3 integrated, 1 RTT (0 resumed), connection migration.
- Wins concentrate on lossy/mobile links; datacentre gains are modest.
- Watch LB imbalance from long-lived connections; cap connection lifetime.

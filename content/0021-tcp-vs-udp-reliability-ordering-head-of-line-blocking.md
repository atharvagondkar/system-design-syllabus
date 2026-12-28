---
title: TCP vs UDP: reliability, ordering, head-of-line blocking
group: 2 · Fundamentals
order: 21
---
# TCP vs UDP: reliability, ordering, head-of-line blocking

> 2.1 Networking & protocols · Priority P0

## Definition

TCP provides a reliable, ordered byte stream over IP: connection handshake, sequence numbers, acknowledgements, retransmission of lost segments, flow control (receiver window) and congestion control (sender window). UDP provides unreliable, unordered datagrams with minimal header: no handshake, no retransmission, no ordering — the application decides what reliability it needs.

## Intuition

TCP's guarantees are exactly right when every byte matters and order matters — web pages, API calls, file transfer. They are exactly wrong when timeliness beats completeness: a retransmitted video frame arriving 200 ms late is useless, and TCP's in-order delivery makes fresh data wait behind it (head-of-line blocking). Choosing between them is choosing which failure you prefer: delay or loss.

## Diagram

```text
TCP:  [seg1][seg2 X lost][seg3] --> receiver waits, retransmit
      ordered byte stream; loss stalls everything behind it (HOL)

UDP:  [dgram1][dgram2 X][dgram3] --> app uses 1 and 3 now
      no order/reliability; app adds only what it needs (QUIC, DNS)
```

## How it works / Formal theory

TCP mechanics that matter for design:

```text
Handshake: SYN, SYN-ACK, ACK = 1 RTT before data (TCP Fast Open can piggyback)
Slow start: congestion window grows exponentially until loss/congestion signal
Retransmission: timeout (RTO) or fast retransmit on 3 duplicate ACKs
Flow control: receiver advertises window; sender may not exceed it
Throughput bound: window / RTT  (64 KB window, 100 ms RTT -> ~5 Mbps max)
                 bandwidth-delay product = bandwidth x RTT = bytes in flight
```

The bandwidth-delay product explains why window scaling matters on fat, long links: 1 Gbps × 100 ms = 12.5 MB must be in flight to saturate the pipe.

Head-of-line (HOL) blocking: TCP delivers bytes in order; one lost segment stalls all later data even if it arrived. HTTP/2 multiplexing many streams over one TCP connection inherits this — one loss stalls every stream. QUIC (UDP-based) gives each stream independent delivery, removing that coupling.

UDP design obligations: if you need reliability, rebuild selective pieces — sequence numbers, ACKs, retransmission of what matters, congestion control (mandatory politeness; uncontrolled UDP can congest networks and get throttled). Protocols built on UDP include DNS, QUIC/HTTP3, WebRTC media, game state sync, and metrics/log shipping where loss is acceptable.

Connection cost comparison: TCP+TLS ≈ 2 RTT before first application byte (TLS 1.3); UDP-based QUIC combines transport+TLS in 1 RTT, 0-RTT on resumption.

## Worked example (hypothetical)

Hypothetical live video / voice call: 1.5 Mbps stream, 50 packets/s of 3.75 KB... more realistically 20 ms audio frames, jitter buffer 60 ms. A lost packet retransmitted via TCP arrives after RTO (often ≥200 ms) — past its playout deadline, and blocks subsequent audio behind it. With UDP: receiver conceals the gap (packet-loss concealment), plays on; late packets are dropped. Result: occasional brief artefacts instead of freezes. Contrast a hypothetical payment API: every byte must arrive exactly and in order; TCP (under HTTPS) is non-negotiable, and application-level idempotency handles retries above it.

```text
TCP:  [1][2][X lost][4][5] -> delivery stalls at 2 until X retransmitted
UDP:  [1][2][  gap  ][4][5] -> play 4,5 on time; conceal gap
QUIC: stream A stalls on its loss; stream B unaffected
```

Throughput check (hypothetical): single TCP flow, 1 Gbps link, 80 ms RTT, 1 MB effective window → max ~100 Mbps (1 MB / 0.08 s × 8). Window scaling or parallel flows needed to fill the link.

## Comparisons & trade-offs

| Property | TCP | UDP |
|---|---|---|
| Delivery | Reliable, ordered | Best-effort, unordered |
| Setup | 1 RTT handshake | None |
| Congestion control | Built in | Application's problem |
| HOL blocking | Yes, per connection | No (per-datagram) |
| Header | 20+ bytes | 8 bytes |
| Typical use | HTTP, DB, files, APIs | Media, games, DNS, QUIC |

## Failure modes & traps

- **Assuming TCP message boundaries**: it is a byte stream; framing (length prefix/delimiter) is the application's job.
- **Nagle + delayed ACK interaction**: small writes delayed up to ~40–200 ms; TCP_NODELAY for latency-sensitive RPC.
- **Uncontrolled UDP floods**: no congestion control harms networks and invites rate limiting.
- **HOL blocking via HTTP/2 on lossy mobile links**: motivation for HTTP/3.
- **TIME_WAIT exhaustion**: many short TCP connections from one host exhaust ephemeral ports; reuse connections.

## Interview follow-ups

**Q: Why is DNS usually UDP?**
A: Small request/response, no setup RTT, retry at application level; TCP fallback for large/truncated answers (DNSSEC, zone transfer).

**Q: Can UDP be reliable?**
A: Yes — application-level ACKs/retransmission (QUIC, WebRTC data channels), selectively, without HOL coupling.

**Q: What limits single-flow TCP throughput?**
A: min(congestion window, receiver window) / RTT; needs window ≥ bandwidth-delay product.

**Q: Gaming position updates: TCP or UDP?**
A: UDP with sequence numbers; stale positions are worthless, newest wins.

**Q: Why did QUIC build on UDP instead of a new IP protocol?**
A: Middleboxes/NATs pass UDP; new transport protocols get blocked. UDP is the deployable substrate.

## Deeper mechanics

Bufferbloat is the TCP pathology worth naming: oversized buffers in routers and endpoints let queues grow until latency reaches seconds while throughput looks healthy, destroying interactive performance on otherwise fast links. Modern congestion controls (BBR and similar) estimate bottleneck bandwidth and round-trip propagation delay directly, pacing packets to keep queues short, and active queue management (fq_codel, ECN marking) signals congestion before buffers fill. For application design the lessons are concrete: set sensible socket buffer sizes, prefer pacing over bursting large writes, and measure latency under load rather than idle ping. UDP-based protocols inherit the obligation to implement congestion control themselves; QUIC does, with per-connection controllers comparable to TCP's. Finally, MTU and fragmentation matter for UDP: datagrams larger than the path MTU fragment at IP layer, and losing one fragment loses the whole datagram, so media and QUIC implementations cap packet sizes around 1200 bytes to stay safely below typical MTUs.

## Deep dive — derivations, edge cases and decision rules

### The window is the real speed limit

TCP throughput is governed by two independent windows, and conflating them produces bad capacity estimates. The receiver window $rwnd$ is flow control: bytes the receiver's buffer can still accept. The congestion window $cwnd$ is the sender's estimate of what the path can carry without loss or excessive queueing. Bytes in flight may not exceed $\min(rwnd, cwnd)$, and those bytes take one round-trip time $R$ to be acknowledged and replaced, so steady-state throughput obeys

$$
T \le \frac{\min(rwnd, cwnd)}{R}, \qquad \text{BDP} = B \times R
$$

where $B$ is bottleneck bandwidth. Saturating a link therefore requires a window at least equal to the bandwidth-delay product; anything smaller leaves the pipe partly empty no matter how fast the endpoints are. This is why window scaling (the TCP option that lifts the original 64 KiB field limit) mattered: without it, a 100 ms path caps near $65536 \times 8 / 0.1 \approx 5.2$ Mbit/s. Congestion control then decides how $cwnd$ evolves. Loss-based algorithms such as CUBIC grow the window until loss, then back off multiplicatively, producing a sawtooth whose average sits below the peak. The classic Mathis result for a long-lived flow under random loss probability $p$ with segment size $MSS$ is approximately

$$
T \approx \frac{MSS}{R \sqrt{p}} \times C
$$

with $C$ near 1.2 depending on the variant. The square root is the design-relevant part: throughput collapses with the square root of loss, so a path with 1% loss is not 1% slower, it can be an order of magnitude slower than the same path lossless. BBR-style controllers instead estimate bottleneck bandwidth and minimum RTT directly and pace packets at that rate.

Head-of-line blocking is also quantitative: with $n$ packets per window and independent loss probability $p$, the chance some loss stalls delivery is $1-(1-p)^n$. At $p = 0.01$ and $n = 100$ that is about 63%, so on a 1%-loss path most windows contain a stall, and every message queued behind the lost segment waits at least until fast retransmit (roughly one extra RTT after three duplicate ACKs) or the retransmission timeout if the tail of the window was lost.

### Second worked example (hypothetical): sensitivity to loss and RTT

Hypothetical: a backup client moves data over a 500 Mbit/s path, $MSS = 1460$ bytes. With $R = 40$ ms and $p = 10^{-4}$, the Mathis bound gives roughly $1460 \times 8 / (0.04 \times 0.01) \approx 29$ Mbit/s per flow — nowhere near the link rate. Raising loss to $p = 10^{-2}$ drops the bound to about 2.9 Mbit/s; halving RTT to 20 ms doubles both figures. The sensitivities are the lesson: throughput scales as $1/R$ and $1/\sqrt{p}$, so moving the endpoint closer (smaller $R$) or fixing a lossy hop beats buying bandwidth. Parallel flows multiply aggregate throughput roughly linearly until the bottleneck saturates, which is why transfer tools open many connections.

### Edge cases and failure analysis

Several failures hide inside "TCP is reliable". Reliability ends at the receiving kernel buffer, not at the application: data ACKed by TCP can still be lost if the process crashes before reading it, so durable delivery needs application acknowledgements. A half-open connection (peer rebooted, NAT mapping expired) can look healthy for hours until a write or keepalive probes it; idle connections therefore need keepalives or application heartbeats with deadlines. Zero-window probes and persist timers handle a receiver that stops reading, but a slow consumer still pins sender memory proportional to $rwnd$. On the UDP side, the dangerous edge is amplification and reflection: a small spoofed request eliciting a large response makes your service a DDoS weapon, so UDP services need response-size discipline and source validation. Fragmentation is the other trap: a datagram split into $k$ IP fragments survives with probability $(1-p)^k$, so large datagrams on lossy paths fail disproportionately; cap datagrams near 1200 bytes.

### Decision rules

- If a late byte is worth less than a missing byte (media, game state, telemetry), use UDP and add sequence numbers plus a jitter or staleness policy; never let retransmission delay fresh data.
- If every byte must arrive exactly once in order, use TCP (or QUIC streams) and put idempotency above it, because transport reliability does not survive process crashes.
- Check $\min(rwnd, cwnd) \ge B \times R$ before blaming bandwidth; on long-fat paths, enable window scaling and autotuning first.
- Treat loss above roughly 0.1% on a bulk TCP path as a throughput incident, not noise, given the $1/\sqrt{p}$ penalty.
- Any custom UDP protocol must implement congestion control and pacing; uncontrolled sending is both harmful and likely to be throttled.

### Sources

- [RFC 9293: Transmission Control Protocol](https://www.rfc-editor.org/rfc/rfc9293)
- [RFC 768: User Datagram Protocol](https://www.rfc-editor.org/rfc/rfc768)

## Cheat sheet

- TCP: reliable ordered stream, 1 RTT setup, congestion+flow control, HOL blocking.
- UDP: datagrams, no guarantees; rebuild only needed reliability.
- Throughput ≤ window/RTT; BDP = bandwidth × RTT bytes in flight.
- Timeliness > completeness (media/games) → UDP; exactness → TCP.
- QUIC = UDP + per-stream reliability + TLS 1.3 in 1 RTT.

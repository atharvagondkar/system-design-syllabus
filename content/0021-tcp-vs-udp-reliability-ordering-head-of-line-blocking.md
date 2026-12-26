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

## Cheat sheet

- TCP: reliable ordered stream, 1 RTT setup, congestion+flow control, HOL blocking.
- UDP: datagrams, no guarantees; rebuild only needed reliability.
- Throughput ≤ window/RTT; BDP = bandwidth × RTT bytes in flight.
- Timeliness > completeness (media/games) → UDP; exactness → TCP.
- QUIC = UDP + per-stream reliability + TLS 1.3 in 1 RTT.

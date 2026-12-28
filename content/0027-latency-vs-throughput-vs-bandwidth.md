---
title: Latency vs throughput vs bandwidth
group: 2 · Fundamentals
order: 27
---
# Latency vs throughput vs bandwidth

> 2.2 Performance concepts · Priority P0

## Definition

**Latency** is the time for one operation to complete (usually quoted as a percentile distribution). **Throughput** is operations completed per unit time (QPS, messages/s). **Bandwidth** is data volume per unit time a link or system can move (Mbps/Gbps, MB/s). They are related but independently constrainable: a system can have enormous throughput and terrible latency (batch pipeline), or low latency and low throughput (single fast server).

## Intuition

The highway analogy holds: latency is trip time for one car, throughput is cars per hour past a point, bandwidth is lanes × speed limit for data volume. Adding lanes (servers) raises throughput without shortening any single trip. Shortening the road (edge placement, fewer hops) cuts latency without adding capacity. Confusing these leads to classic errors: "we added servers, why is the page still slow?" — because the bottleneck was sequential hops, not capacity.

## Diagram

```text
Latency:    request |---- time ----> response        (ms, p99)
Throughput: requests/sec completed  [=====>]          (QPS)
Bandwidth:  bytes/sec on the link   [=====>]          (Gbps)
Wider pipe raises throughput/bandwidth; latency floor is distance+hops.
```

## How it works / Formal theory

Relations:

```text
throughput <= concurrency / latency        (Little's Law rearranged)
max QPS per connection = 1 / RTT           (if strictly sequential)
bandwidth needed = QPS x payload size
transfer time = payload / bandwidth + RTT  (latency floor from propagation)
bandwidth-delay product = bandwidth x RTT  (bytes in flight to fill pipe)
```

Pipelining and parallelism trade latency for throughput: batching 100 records per request amortises per-request overhead (throughput up) but adds batching delay (latency up). Parallel fan-out cuts latency to max(hops) instead of sum(hops) but multiplies load. Compression trades CPU latency for bandwidth.

Queueing couples them under load: as utilisation approaches 100%, queueing delay explodes, so pushing throughput to the ceiling destroys latency. Operating point choice — provision for 50–70% peak utilisation — is buying latency headroom with idle capacity.

Different resources bind differently: CPU-bound services scale throughput with cores; network-bound transfers scale with bandwidth; latency-bound interactions (chat, gaming, trading) scale with proximity and hop count, and no amount of server fleet fixes a 150 ms round trip.

Measurement discipline: latency as p50/p95/p99 per operation; throughput as sustained QPS at a stated latency SLO (peak QPS without latency bound is meaningless — any system achieves high throughput if queues grow unboundedly); bandwidth as bytes/s with direction (ingress vs egress priced differently).

## Worked example (hypothetical)

Hypothetical API: single request latency 50 ms server-side, sequential client. One connection: max 20 QPS. With 500 concurrent connections: throughput = 500 / 0.05 = 10,000 QPS at the same 50 ms latency — concurrency bought throughput. Now a page needing 10 sequential API calls: latency 500 ms regardless of fleet size; parallelising calls cuts it to ~50–70 ms; aggregating into one BFF call cuts round trips. Bandwidth check: 10,000 QPS × 20 KB response = 200 MB/s = 1.6 Gbps egress — link and cost planning, separate from QPS.

```text
latency problem: 10 sequential 50ms calls = 500ms -> parallelise/aggregate
throughput problem: 10k QPS needed -> concurrency + server fleet
bandwidth problem: 1.6 Gbps egress -> compress, paginate, CDN
```

Batch pipeline contrast (hypothetical): nightly ETL moves 5 TB in 2 hours = ~5.5 Gbps throughput, latency per record ~hours. Excellent throughput, useless for interactive queries. Both numbers must be specified to describe a system.

## Comparisons & trade-offs

| Intervention | Latency | Throughput | Bandwidth |
|---|---|---|---|
| Add servers | ~unchanged | Up | More aggregate |
| Move to edge/CDN | Down sharply | Up (offload) | Origin down |
| Batch requests | Up (wait to fill) | Up (amortise) | Similar |
| Parallel fan-out | Down to max hop | Load multiplied | Up |
| Compression | CPU up, transfer down | Up if network-bound | Down |
| Bigger payloads, fewer calls | Fewer RTTs | Similar | Up per call |

## Failure modes & traps

- **Scaling throughput to fix latency**: more servers do not shorten sequential hop chains.
- **Quoting QPS without latency bound**: unbounded queues fake infinite throughput.
- **Ignoring bandwidth cost**: high-QPS large-payload designs die on egress bills.
- **Utilisation at 95%**: queueing delay multiplies latency exactly at peak.
- **Averages**: mean latency hides tail; throughput at p99 SLO is the honest figure.

## Interview follow-ups

**Q: Page slow but servers idle — diagnosis?**
A: Latency-bound: sequential calls, RTTs, payload transfer, render. Trace hops; parallelise/aggregate/cache.

**Q: How to raise throughput without hurting latency?**
A: Add capacity (servers, partitions) and keep utilisation moderate; avoid batching delays on interactive paths.

**Q: Bandwidth vs throughput for video?**
A: Throughput in streams/s is trivial; bandwidth (Gbps egress) and its cost dominate.

**Q: Why does batching help Kafka-style systems?**
A: Amortises per-message overhead and improves compression; latency cost acceptable for async pipelines.

**Q: Latency floor for global users?**
A: Propagation: ~5 µs/km fibre; intercontinental RTT 100–200 ms regardless of engineering.

## Deeper mechanics

Measurement methodology can manufacture false conclusions about all three quantities. Throughput measured with closed-loop load generators (fixed concurrency) understates queueing collapse, because clients slow down as latency rises; open-loop generators that offer load at a fixed rate reveal true saturation behaviour. Latency measured server-side excludes network and client render, flattering the numbers users experience. Bandwidth measured as link capacity ignores protocol overhead, retransmissions and the fact that egress pricing, not capacity, is usually the binding constraint. Coordinated omission is the subtle trap: a load generator that waits for responses before sending more requests fails to record the requests that would have queued during a stall, hiding tail latency precisely when it matters. Naming these pitfalls — open versus closed loop, measurement point, coordinated omission — demonstrates performance-engineering maturity beyond reciting definitions, and interviewers at infrastructure-heavy companies probe exactly there.

## Deep dive — derivations, edge cases and decision rules

### Three quantities, three different bottlenecks

Latency, throughput, and bandwidth are linked by accounting identities but limited by different physics. Latency decomposes into propagation, transmission, processing, and queueing:

$$
L = L_{\text{prop}} + \frac{S}{B} + L_{\text{proc}} + L_{\text{queue}}
$$

where $S$ is payload size and $B$ is link bandwidth. Propagation is bounded by light speed in fibre, roughly 5 microseconds per kilometre, so a 10,000 km path imposes about 50 ms one-way before any equipment is involved; no fleet size negotiates with that term. Throughput for a closed system with concurrency $C$ and mean latency $L$ obeys $X = C / L$ by Little's Law, which is why a single sequential client on an 80 ms path caps at 12.5 requests per second however fast the server is, and why raising concurrency raises throughput without touching latency. Bandwidth demand is throughput times payload, $B_{\text{needed}} = X \times S$, and it is priced and provisioned separately from request rate: a low-QPS video service can saturate links while a high-QPS metadata service barely registers on them.

Queueing is the coupling term that makes the three quantities fight. As utilisation $\rho$ approaches one, queueing delay grows roughly as $\rho/(1-\rho)$ times service time in simple models, so the last increments of throughput are bought with disproportionate latency. Batching trades in the opposite direction: waiting to accumulate $n$ items amortises per-request overhead and improves compression, raising throughput and effective bandwidth, while adding up to the batching interval to every item's latency. Compression itself is a three-way trade — CPU latency spent to reduce $S/B$ transmission time and bandwidth cost — worthwhile exactly when links, not processors, are the constraint.

### Second worked example (hypothetical): sensitivity of a sync service

Hypothetical: a photo-sync client uploads 200 photos of 3 MB each over a 25 Mbit/s uplink with 60 ms RTT. Pure transmission time is $200 \times 3 \times 8 / 25 = 192$ seconds; bandwidth is the binding constraint and protocol cleverness cannot beat it. If uploads are strictly sequential with one request per photo, round trips add $200 \times 0.06 = 12$ seconds, a 6% tax. Shrink the payload instead — thumbnails of 60 KB for a preview sync — and transmission falls to about 3.8 seconds while sequential round trips still cost 12 seconds, so latency now dominates and parallelism or batching is the fix: eight concurrent uploads cut round-trip exposure to roughly 1.5 seconds. Sensitivity runs both ways: doubling bandwidth halves the first scenario and barely helps the second; halving RTT does the reverse. The diagnostic rule follows directly — measure which term of the latency decomposition dominates before choosing an intervention, because bandwidth purchases, concurrency changes, and edge placement each attack exactly one term.

### Edge cases and failure analysis

Measurement artefacts routinely invert conclusions. Closed-loop load generators fix concurrency, so as latency rises they offer less load and report a flattering throughput ceiling; open-loop generators offering a fixed rate reveal queueing collapse. Coordinated omission is the subtler version: a client that waits for each response before sending the next never records the requests that would have queued during a stall, so tail latency vanishes from the data precisely when it matters. Server-side latency measurement excludes network and client rendering, understating user-perceived latency by the full propagation term. Bandwidth figures mislead when they quote link capacity rather than achieved goodput after protocol overhead, retransmissions, and competing traffic, and egress pricing often binds before capacity does. Finally, averages corrupt all three quantities: mean latency hides the tail, peak throughput without a latency bound is achievable by any system with an unbounded queue, and average bandwidth hides the burst that saturates a link for the seconds users notice.

### Decision rules

- Diagnose before scaling: if servers are idle and users wait, it is latency (hops, RTT, sequential calls); if queues grow, it is throughput; if links saturate or egress bills spike, it is bandwidth.
- Quote throughput only at a stated latency SLO and utilisation; a QPS number without those is marketing, not engineering.
- Attack propagation with placement (edge, regions) and hop reduction; attack transmission with compression, pagination, and smaller payloads; attack queueing with headroom.
- Run latency-sensitive tiers at roughly 50–70% peak utilisation so queueing delay stays a small multiple of service time.
- Batch only where the added waiting time fits the latency budget; never batch interactive paths to chase throughput.
- Measure latency at the client or edge with percentiles, and load-test open-loop to avoid coordinated omission.

### Sources

- [Dean and Barroso, The Tail at Scale, Communications of the ACM (2013)](https://doi.org/10.1145/2408776.2408794)
- [Little, A Proof for the Queuing Formula L = λW, Operations Research (1961)](https://doi.org/10.1287/opre.9.3.383)

## Cheat sheet

- Latency = time/op (percentiles); throughput = ops/s at stated latency; bandwidth = bytes/s.
- Throughput ≤ concurrency ÷ latency; sequential client QPS ≤ 1/RTT.
- Bandwidth = QPS × payload; transfer time = payload/bandwidth + RTT.
- Add servers → throughput; remove hops/proximity → latency; compress/CDN → bandwidth.
- Queueing near saturation destroys latency; run 50–70% peak utilisation.

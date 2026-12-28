---
title: Backpressure in request paths
group: 3 · Load balancing & traffic
order: 61
---

# Backpressure in request paths

## Definition

Backpressure is the mechanism by which a slow consumer signals producers to slow down, instead of silently buffering unboundedly or dropping work. In request paths it appears as bounded queues with blocking/rejecting producers, TCP flow control, HTTP/2 flow-control windows, reactive-streams demand signalling, and concurrency limits propagated upstream. The core principle: every buffer between producer and consumer is finite, and when it fills, something explicit must happen — slow the producer, shed load, or spill to durable storage with eyes open.

## Intuition

A garden hose with a kink: pressure builds backward to the tap. If the tap ignores it, something bursts — in software, memory. Unbounded queues are the burst: a fast producer and slow consumer convert a rate mismatch into gigabytes of buffered messages and minutes of latency, then an OOM kill. Backpressure makes the mismatch visible at the producer, where the cheapest responses live: slow down, batch, shed low-priority work, or scale consumers.

## Diagram

```text
Producer --> [bounded buffer] --> Consumer (slower)
                  | full
                  v
        Backpressure signal: slow down / block / drop / spill to log
Unbounded buffer = memory growth + stale work + OOM. Policy per stream.
```

## How it works / Formal theory

Mechanisms by layer: TCP receive windows stop a sender when the receiver's buffer fills (but application-level queues behind the socket can still grow unboundedly if the app reads eagerly into memory). HTTP/2 and gRPC flow control credit-based windows per stream/connection. Reactive streams (Project Reactor, RxJava, Akka Streams) formalise demand: consumers request(n) items, producers must not exceed demand. Queue-based systems use bounded queues with producer blocking, rejection, or spill-to-disk policies; Kafka consumer lag is backpressure made visible, and producer rate limiting or partition scaling is the response. In request/response services, concurrency limits and load shedding are the backpressure signal, returned as fast 429/503s.

Sizing buffers is latency arithmetic: a buffer of B items at consumer rate μ adds up to B/μ delay for the last item. A 100,000-message queue draining at 1,000/s means 100 s of added latency at full buffer — if the freshness budget is 5 s, the buffer should hold at most ~5,000 or producers must be throttled earlier. Little's Law again: in-flight = rate × latency, so bounding latency means bounding in-flight work end-to-end, not per hop. End-to-end backpressure chains matter: if the database slows, the service must slow its intake, and the gateway must shed — a single unbounded queue anywhere breaks the chain and hides the signal until it bursts.

Choosing the overflow policy is a product decision per stream: block (batch pipelines where completeness matters and producers can wait), drop oldest/newest (metrics, telemetry, location updates where freshness beats completeness), sample (high-volume logs), spill to durable log (orders, payments — effectively moving the buffer to Kafka with retention and lag alarms), or reject with retry guidance (interactive APIs). What is not acceptable is the default unbounded in-memory queue chosen by accident.

```text
max_buffer_delay = buffer_size / consumer_rate
bound in-flight end-to-end: in_flight = rate x latency_budget
policies: block | drop | sample | spill to log | reject 429/503
```

```text
Producer ─▶ [bounded queue B] ─▶ Consumer (rate μ)   queue full ─▶ producer slows / sheds
DB slows ─▶ service concurrency limit ─▶ gateway sheds ─▶ clients back off
```

## Worked example

Hypothetical: an ingestion service accepts 20,000 events/s and writes to a database sustaining 12,000/s. An unbounded in-memory queue absorbs the 8,000/s deficit; after 10 minutes it holds 4.8 million events, roughly 5 GB at 1 KB each, event latency exceeds 6 minutes, and the process OOMs, losing everything buffered. Redesigned with a bounded queue of 60,000 (5 s of consumer rate) and producer backpressure: when the queue fills, the API returns 429 with Retry-After for low-priority event types and spills billing-critical events to a Kafka topic with lag alerting. Clients slow down, database load stays at its sustainable rate, latency for accepted events stays under 5 s, and scaling consumers to 25,000/s drains the spilled backlog in a controlled way.

## Comparisons & trade-offs

| Mechanism | Signal | Producer response | Best for |
|---|---|---|---|
| TCP/HTTP2 flow control | Window exhausted | Kernel/framework pauses sending | Streaming, large transfers |
| Reactive streams demand | request(n) credits | Emit only on demand | In-process async pipelines |
| Bounded queue + block | Queue full | Producer thread waits | Batch, completeness-critical |
| Bounded queue + reject | Queue full | 429/503 + Retry-After | Interactive APIs |
| Durable log + lag alarms | Consumer lag grows | Scale consumers, throttle producers | Event pipelines, orders |
| Drop/sample | Buffer full | Discard oldest/sample | Telemetry, metrics, locations |

## Failure modes & traps

- Unbounded queues as the default, converting rate mismatches into memory exhaustion and data loss.
- Reading eagerly from sockets into application memory, defeating TCP flow control that would have applied backpressure for free.
- Buffers sized by count with no latency maths, so a 'safe' queue adds minutes of delay at drain rate.
- Backpressure that stops at one hop: service slows intake but gateway keeps accepting, moving the unbounded queue upstream.
- Dropping silently with no metrics, so data loss is discovered by customers instead of dashboards.

## Interview follow-ups

**Q: Backpressure vs load shedding — same thing?**

Related: backpressure is the signal propagating upstream; shedding is one possible response at the edge. A well-designed path propagates pressure to where shedding or slowing is cheapest.

**Q: How big should a buffer be?**

From the latency budget: buffer ≤ consumer rate × acceptable added delay. Bigger buffers only delay the inevitable if sustained arrival exceeds service rate.

**Q: When is dropping the right policy?**

When freshness beats completeness — metrics, presence, location, telemetry. Drop oldest, count drops, and alarm on drop rate.

**Q: How does Kafka change backpressure design?**

The log is a durable, huge buffer, so producers rarely block; backpressure becomes consumer-lag management, retention sizing, and producer throttling when lag threatens freshness.

**Q: What breaks backpressure chains in practice?**

Thread pools with unbounded queues, fire-and-forget async calls, and retries that re-inject load. Audit every queue in the path for bounds and overflow policy.

## Deep dive — derivations, edge cases and decision rules

Model one stage as a fluid queue. Let $\lambda(t)$ be offered rate, $\mu$ the sustainable service rate, and $Q(t)$ queued items. Whenever the queue is non-empty, $\frac{dQ}{dt} = \lambda(t) - \mu$; when it is empty, departures cannot exceed arrivals. Stability over any long window therefore requires average $\lambda < \mu$, not merely a large buffer: a buffer only buys time $T_{fill} = B / (\lambda - \mu)$ before a sustained excess $\lambda - \mu$ fills capacity $B$. Credit-based flow control turns this into an invariant. If a consumer grants $C$ credits and replenishes one credit per completed item, in-flight work satisfies $N(t) \le C$ at all times, so by Little's law the queueing delay attributable to that stage is bounded by roughly $C / \mu$. This is why HTTP/2 window size and reactive-streams `request(n)` are latency controls, not just memory controls: doubling credits doubles worst-case buffering delay at fixed throughput. Conversely, a credit pool smaller than the bandwidth-delay product, $C < \mu \cdot RTT_{feedback}$, starves the consumer, because credits return too slowly to keep it busy. The usable credit range is therefore bracketed on both sides.

$$
T_{fill} = \frac{B}{\lambda - \mu}, \qquad \mu \cdot RTT_{feedback} \;\lesssim\; C \;\lesssim\; \mu \cdot D_{max}
$$

Hypothetical sensitivity example, distinct from the ingestion case above: a video-transcoding gateway accepts jobs at $900$ jobs/min while workers finish $600$/min during a codec regression. With $B = 3{,}000$ queued jobs, $T_{fill} = 3000 / 300 = 10$ minutes of grace, and the last admitted job waits about $3000/600 = 5$ minutes before starting. If the product promises start within $2$ minutes, then $C \le 600 \times 2 = 1{,}200$ credits is the honest cap, and $1{,}800$ of those buffer slots should never have existed. Now vary the regression: at $\mu = 300$/min, the same $1{,}200$ credits imply a $4$-minute wait, so a static credit pool silently breaks the promise when service rate halves. A delay-based controller that sheds when measured queueing delay exceeds $2$ minutes adapts, whereas a count-based limit does not. If instead $\lambda$ spikes to $1{,}800$/min for only $90$ seconds with $\mu$ healthy at $600$/min, excess volume is $(1800-600) \times 1.5 = 1{,}800$ jobs; absorbing that burst inside the $2$-minute promise is impossible, so some jobs must be rejected or deferred to a durable backlog with a different, explicitly longer promise.

Edge cases concentrate where the signal is distorted. Head-of-line blocking: one slow stream consuming shared connection credits stalls unrelated streams unless credits are per-stream and per-tenant. Retry amplification: producers that respond to rejection with immediate retries raise $\lambda$ precisely when $\mu$ fell, so rejection without jittered backoff can convert backpressure into a self-sustaining overload. Priority inversion: a bounded queue filled with low-value batch jobs blocks interactive jobs behind them; separate queues or weighted admission per class are required, not one FIFO. Feedback delay: if the control loop's measurement lag approaches $T_{fill}$, controllers oscillate between over-admission and starvation. Finally, spill-to-log is not free backpressure removal; it moves $Q(t)$ to retention, and if consumer lag grows past retention, data loss replaces rejection.

Decision rules: size every buffer from a delay budget, $B \le \mu_{p10} \cdot D_{max}$, using a degraded service rate rather than peak; alarm when queueing delay, not depth, exceeds $50\%$ of $D_{max}$ for $5$ minutes. Set credits at least $\mu \cdot RTT_{feedback}$ plus $20\%$ headroom, and no more than the delay cap. Reject fast, within $10$ ms, with `Retry-After` plus jitter guidance, once predicted wait exceeds the promise; never accept work you already know will miss its deadline. Reserve at least $10\%$ of admission capacity for interactive traffic separate from batch. Treat sustained $\lambda > 0.85\mu$ for $15$ minutes as a scaling or shedding trigger, because queueing delay grows hyperbolically as utilisation approaches $1$.

### Sources

- [RFC 9113: HTTP/2](https://datatracker.ietf.org/doc/html/rfc9113)
- [Reactive Streams specification](https://www.reactive-streams.org/)

## Cheat sheet

- Finite buffers everywhere; full buffer must trigger an explicit policy.
- Buffer delay = size / drain rate; size from latency budget.
- Propagate pressure end-to-end or the queue just moves upstream.
- Policies: block, reject, drop, sample, spill to durable log.
- Consumer lag and drop rates are first-class health signals.

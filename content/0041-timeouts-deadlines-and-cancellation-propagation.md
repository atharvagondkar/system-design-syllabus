---
title: Timeouts, deadlines and cancellation propagation
group: 2 · Fundamentals
order: 41
---

# Timeouts, deadlines and cancellation propagation

## Definition

A timeout bounds how long a caller waits for one attempt; a deadline is an absolute point in time by which the whole operation must finish, propagated across every hop so downstream work stops when the answer is no longer useful. Cancellation propagation is the mechanism — context objects, gRPC deadlines, HTTP/2 stream resets, database statement timeouts — that turns 'the client gave up' into 'the system stopped spending resources'. Together they prevent slow dependencies from converting into thread-pool exhaustion and cascading failure.

## Intuition

Without deadlines, a request is like a relay team where each runner waits forever for the baton: one stalled leg freezes everyone behind it, and the crowd at the start keeps growing. A deadline is the race clock. Each participant can see how much time remains, decides whether starting is worthwhile, and abandons work that cannot finish before the clock runs out — freeing capacity for requests that still can succeed.

## Diagram

```text
User SLO 800ms
  Gateway (deadline: now+800ms)
    -> Service A (remaining ~600ms)
         -> DB call (timeout 200ms)   -> Service B (remaining ~300ms)
Deadline expiry: cancel downstream work, free threads/connections.
Retry only if remaining budget fits another attempt + backoff.
```

## How it works / Formal theory

Budget arithmetic drives the design. If the user-facing SLO is 800 ms and the handler does 100 ms of its own work plus two serial downstream calls, each call gets at most roughly 300 ms with headroom, not a default 30-second socket timeout. Deadlines should shrink as they propagate: a service receiving a request with 500 ms remaining sets its own downstream timeouts to min(its configured cap, remaining − reserve). gRPC carries this natively as an absolute deadline in metadata; in HTTP systems it is often a header such as X-Deadline-Ms or a remaining-budget value, with care for clock skew by sending durations rather than timestamps between machines.

Timeouts exist at several layers and must be ordered: connect timeout (short, ~100–250 ms within a region), read/response timeout per attempt, overall request deadline, and queue-wait timeout before work even starts. Little's Law shows why this matters: with 200 threads and a downstream that hangs for 30 s, a service sustains under 7 requests/s through that path; at a 300 ms timeout the same pool sustains hundreds per second of failed-but-fast responses, preserving capacity for healthy traffic. Hedged requests and retries only make sense inside the remaining budget — retrying after the deadline has passed is pure waste that amplifies load during incidents.

Cancellation must reach the expensive resource: cancelling the HTTP handler while the SQL query runs for another minute, or the GPU inference continues, saves nothing. Wire context cancellation into database drivers (statement timeout), downstream RPCs, queue consumers (check deadline before starting a message), and batch loops. Also distinguish client disconnects — stop work nobody wants — from internal deadlines, and log deadline-exceeded separately from downstream errors so dashboards show budget exhaustion versus dependency failure.

```text
remaining = deadline - now;  downstream_timeout = min(cap, remaining - reserve)
max_throughput_through_hang = threads / hang_duration   (Little's Law)
retry only if remaining > expected_attempt_latency + backoff
```

```text
Client deadline 800ms ─▶ API (700 left) ─▶ Service A (450 left) ─▶ DB stmt timeout 400ms
                              └──▶ Service B (cancelled when budget expires)
```

## Worked example

Hypothetical: a search API has a 600 ms p99 budget. It fans out to 6 shard services in parallel; each shard is 99% likely to answer within 200 ms, so the chance at least one exceeds 200 ms is 1 − 0.99^6 ≈ 5.8% — the fan-out tail dominates. Setting a per-shard deadline of 250 ms and returning partial results from the shards that answered keeps p99 near 300 ms including merging, at the cost of occasionally missing one shard's documents. Without the deadline, a single hung shard with a 5-second socket timeout would push those 5.8% of requests to 5 seconds, blowing the SLO and holding connection-pool slots that then queue healthy requests behind them.

## Comparisons & trade-offs

| Mechanism | Scope | Typical value | Failure it prevents |
|---|---|---|---|
| Connect timeout | TCP/TLS establishment | 100–250 ms intra-region | Dead host stalls |
| Per-attempt timeout | One RPC/HTTP call | p99 of dependency + margin | Slow dependency pile-up |
| Deadline | Whole operation, propagated | User SLO minus reserve | Work nobody is waiting for |
| Queue-wait timeout | Before execution starts | Small fraction of budget | Executing already-stale requests |
| Statement timeout | Database query | Below caller's remaining budget | Runaway queries holding locks |

## Failure modes & traps

- Default library timeouts (30 s, 60 s, infinite) are the most common cause of cascading failure; every outbound call needs an explicit, budgeted timeout.
- Setting the client timeout shorter than the server's work guarantees wasted server effort and client retries that double the load.
- Propagating absolute timestamps across machines with skewed clocks causes premature or never-firing deadlines; propagate remaining duration.
- Retrying without checking remaining budget turns a latency incident into a load incident.
- Cancelling only the edge handler while queries and downstream calls continue saves no capacity where it matters.

## Interview follow-ups

**Q: How do you pick a timeout value for a dependency?**

From its latency distribution under load: around p99–p99.5 plus margin, capped by the caller's remaining budget. A timeout far above p99.9 only delays failure detection; far below p95 manufactures errors.

**Q: Deadline or per-call timeout — which matters more?**

The deadline, because it composes across hops and retries. Per-call timeouts are how each hop enforces its slice of the deadline; without propagation, nested timeouts multiply into minutes.

**Q: What do you return when the deadline expires mid-fan-out?**

Partial results if the product tolerates them (search, recommendations), otherwise a fast, explicit timeout error. Decide per endpoint in advance; do not improvise during an incident.

**Q: How does cancellation interact with retries?**

A retry is a new attempt inside the same deadline. Check remaining budget before each attempt, use backoff with jitter, and stop when the next attempt cannot plausibly finish in time.

**Q: Should queue consumers honour deadlines?**

Yes: if a message's usefulness expires (OTP, price quote), check age before processing and drop or deprioritise stale work instead of spending capacity on answers nobody needs.

## Deep dive — derivations, edge cases and decision rules

A deadline is best modelled as a resource that is consumed by queueing as well as by execution. Suppose a request enters with budget $B$, spends $q_i$ waiting at hop $i$, $s_i$ being served there, and $n_i$ in network transit. It can only succeed if the serial sum, not each term individually, fits inside $B$ with a reserve $R$ for serialisation and the return path. That distinction explains a common production surprise: every service reports latency inside its own timeout, yet the end-to-end request still misses its SLO because five individually acceptable waits accumulated. For parallel branches the relevant term is the maximum branch latency, so fan-out converts a per-branch tail probability into a request-level tail probability. If branch latencies were independent with distribution function $F(t)$, the probability that all $k$ branches finish by $t$ is $F(t)^k$; independence is optimistic during a shared dependency or availability-zone event, when the branches slow together.

$$P(\text{all } k \text{ branches by } t) = F(t)^k, \qquad B \ge R + \sum_i (q_i + s_i + n_i)$$

Timeout placement also determines how much useless work the fleet performs. Let $\lambda$ be arrival rate and $W$ the mean time a doomed request occupies a worker before abandonment. By Little's law the doomed population is $\lambda W$, and that population competes with healthy requests for threads, connections, and downstream quotas. Cutting $W$ from 10 seconds to 250 milliseconds therefore does more than improve an error message: at 2,000 arrivals per second it shrinks the zombie population from 20,000 to 500 workers. Cancellation propagation attacks the same term at the server side, because a client-side timeout that leaves the query running reduces caller occupancy but not database occupancy.

**Hypothetical sensitivity analysis.** Consider a checkout path with a 900 ms budget, 120 ms of local work, and two serial calls whose p50, p95, and p99 latencies are 80/220/480 ms and 60/180/390 ms. Naively adding p99s gives 990 ms before reserve, so a p99 end-to-end target is already impossible even though each dependency looks reasonable in isolation. Allocating 380 ms to the first call and 300 ms to the second, with 100 ms reserve, deliberately sacrifices roughly the slowest 1–2% of each call in exchange for predictable failure. If traffic doubles and queueing adds 100 ms before the first call, the correct response is not to stretch both timeouts to 480 and 400 ms; that merely lets more requests enter a saturated system and finish late. Load shedding, a shorter queue-wait limit, or degraded checkout features preserve a smaller number of on-time completions. Conversely, if the calls are made parallel because they are independent, the budget term becomes approximately $\max(380,300)$ ms rather than their sum, buying about 300 ms that can be spent on one bounded retry.

Edge cases cluster around clocks and partial completion. A deadline transmitted as an absolute wall-clock timestamp inherits skew between machines, whereas a remaining-duration header loses only transit time; neither helps if a process is paused by garbage collection after checking the budget and before issuing the call, so the check must be repeated as late as practical. Cancellation is cooperative in most runtimes: a CPU-bound loop, a blocking driver without a statement timeout, or a lock wait that ignores context can continue long after the caller has gone. Non-idempotent writes create a harder ambiguity, because deadline expiry does not reveal whether the write committed; the client needs an idempotency key or a status lookup rather than a blind retry. Streaming responses need a separate idle or inter-message timeout, since a healthy stream may legitimately outlive any fixed total deadline. Finally, retries and hedges consume the same budget and multiply downstream load, so their admission should depend on remaining time and on a retry budget expressed as a fraction of original requests.

Decision rules follow from the arithmetic. Set the outer deadline from the user-visible SLO, subtract measured reserve, then allocate the remainder across serial hops rather than copying one global timeout everywhere. Reject or degrade work at dequeue time when remaining budget is below the p50 service time, because starting it has a low success probability and a certain capacity cost. Permit a retry only when remaining time exceeds backoff plus a realistic attempt latency, and cap retries to a small percentage of traffic during dependency distress. Alert separately on deadline-exceeded, client-cancelled, and downstream-error outcomes; merging them hides whether the fault is budget allocation, user abandonment, or dependency failure. Treat any outbound call without an explicit connect, attempt, and overall bound as a defect in review.

### Sources

- [gRPC deadlines guide](https://grpc.io/docs/guides/deadlines/)
- [Go context package documentation](https://pkg.go.dev/context)

## Cheat sheet

- Timeout = one attempt; deadline = whole operation, propagated and shrinking per hop.
- Budget from the SLO backwards; never accept library defaults of 30 s+.
- Little's Law: hang duration directly caps throughput through a fixed pool.
- Propagate remaining duration, not absolute timestamps (clock skew).
- Cancellation must reach DB statements and downstream RPCs to free real capacity.

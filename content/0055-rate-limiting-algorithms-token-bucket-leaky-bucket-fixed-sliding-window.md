---
title: Rate limiting algorithms: token bucket, leaky bucket, fixed/sliding window
group: 3 · Load balancing & traffic
order: 55
---

# Rate limiting algorithms: token bucket, leaky bucket, fixed/sliding window

## Definition

Rate limiting caps how many requests a client (or tenant, IP, API key) may make in a period, protecting backends from overload and abuse and enforcing fair-use quotas. The core algorithms are fixed window counters, sliding window counters/logs, token bucket, and leaky bucket. They differ in burst behaviour, memory cost, and accuracy at window boundaries — differences that matter when a limit is both a product promise (quota) and a safety mechanism (overload protection).

## Intuition

Picture a nightclub door. Fixed window lets 100 people in per hour, resetting on the hour — so 100 can enter at 11:59 and 100 more at 12:00. Token bucket hands out tokens at a steady rate and lets you spend saved tokens in a burst, like a bus pass that accumulates rides. Leaky bucket is a queue that drains at a fixed rate, smoothing arrivals into a constant stream. Choosing among them is choosing what burst shape you consider acceptable.

## Diagram

```text
Token bucket:  tokens refill r/s, bucket cap b; request spends 1
               [####    ] burst up to b, sustained rate r
Leaky bucket:  queue drains at fixed rate; smooths output
Fixed window:  count per minute; 2x burst across boundary
Sliding log/counter: exact-ish window, more memory/compute
```

## How it works / Formal theory

Fixed window: count per (key, window) in a counter with TTL; O(1) memory and trivial in Redis (INCR + EXPIRE), but boundary bursts allow up to 2× the limit across a window edge. Sliding window log stores timestamps of recent requests and counts those within the last interval — exact, but memory grows with limit size (a 10,000/min limit stores 10,000 timestamps per key). Sliding window counter approximates by weighting the previous window's count by overlap fraction, giving near-exact behaviour at fixed-window cost; this is what many production limiters use.

Token bucket: tokens accrue at rate r up to capacity b; each request spends one (or a cost-weighted number). Sustained rate is r, burst size is b, and the state per key is just (tokens, last_refill_time), computed lazily on each request: tokens = min(b, tokens + r × Δt). This maps naturally to API quotas ('100/s sustained, burst 200') and to weighted costs where expensive endpoints spend more tokens. Leaky bucket as a queue meters output at a constant rate, adding queueing delay instead of rejecting; as a meter (GCRA — generic cell rate algorithm) it is mathematically equivalent to token bucket with different bookkeeping. GCRA needs only one timestamp per key (theoretical arrival time), making it memory-lean for huge key counts.

Response semantics complete the design: reject with 429 and Retry-After (and ideally X-RateLimit-Limit/Remaining/Reset headers), or queue/delay for internal traffic shaping. Limits should be layered — global safety limit, per-tenant quota, per-IP abuse limit, expensive-endpoint limit — because each protects against a different failure. Cost-based limiting (tokens proportional to estimated work: rows scanned, tokens generated for LLM APIs) is fairer than request counting when request costs vary by orders of magnitude.

```text
token_bucket: tokens = min(burst, tokens + rate x dt); allow if tokens >= cost
sliding_counter ≈ prev_count x overlap_fraction + current_count
fixed_window worst burst = 2 x limit across boundary
```

```text
Requests ─▶ limiter (per-key bucket: rate r, burst b) ─allow─▶ backend
                                          └─empty─▶ 429 + Retry-After
```

## Worked example

Hypothetical: an API promises partners 1,000 requests/min with bursts allowed. A fixed-window implementation lets a partner send 1,000 at 11:59:59 and 1,000 at 12:00:01 — 2,000 requests in 2 seconds, 30× the intended instantaneous rate, briefly overwhelming a backend sized for smooth load. Switching to token bucket with r = 16.7/s and b = 200 caps any burst at 200 while preserving the 1,000/min average; backend peak load from this partner drops by an order of magnitude. State cost: 50,000 partner keys × ~50 bytes of bucket state is about 2.5 MB in Redis — trivial. The product conversation changes too: 'burst 200, sustained 16.7/s' is a clearer contract than a window that behaves differently at boundaries.

## Comparisons & trade-offs

| Algorithm | Burst behaviour | Memory/key | Accuracy | Typical use |
|---|---|---|---|---|
| Fixed window | 2× at boundary | 1 counter | Coarse | Simple quotas |
| Sliding window log | Smooth, exact | O(limit) timestamps | Exact | Low limits, strict fairness |
| Sliding window counter | Smooth | 2 counters | Near-exact | General API limiting |
| Token bucket | Controlled burst = capacity | 2 numbers | Exact for rate+burst | API quotas, cost-weighted limits |
| Leaky bucket/GCRA | Output smoothed/delayed | 1 timestamp | Exact | Traffic shaping, huge key counts |

## Failure modes & traps

- Fixed windows on safety-critical limits, where the boundary 2× burst is exactly the overload you were preventing.
- Counting requests when request costs vary 100×; one client runs expensive reports inside a 'fair' request limit.
- Returning 429 without Retry-After, so well-behaved clients retry immediately and worsen congestion.
- One global bucket for all tenants, letting the loudest client consume everyone's quota.
- Limits enforced only at the edge while internal retries and batch jobs bypass them and overload the same backend.

## Interview follow-ups

**Q: Token bucket or sliding window for a public API?**

Token bucket: it expresses sustained rate plus burst explicitly, supports cost-weighted requests, and needs O(1) state. Sliding counter is a fine alternative when quotas are defined per minute/hour.

**Q: How do you pick burst capacity?**

From backend headroom and client behaviour: burst should absorb legitimate spikes (page load fan-out) without exceeding what backends can absorb from all clients bursting simultaneously.

**Q: What should a limited client receive?**

429 with Retry-After and limit/remaining/reset headers, so clients can back off intelligently. For internal callers, consider queueing or load shedding with priority instead.

**Q: How are LLM API limits different?**

They limit tokens (input+output) and requests separately, because cost scales with tokens. Cost-weighted token buckets generalise: spend proportional to estimated work, reconcile after completion.

**Q: Where should limiting live?**

Edge/gateway for per-client quotas, plus service-level concurrency limits for self-protection. Defence in depth, because each layer sees different identity and cost information.

## Deep dive — derivations, edge cases and decision rules

### Mechanism and capacity derivation

Each algorithm is best understood as a bound on admissions over any interval. A token bucket with refill rate $r$ and capacity $b$ guarantees that admissions in any window of length $\tau$ satisfy

$$
A(\tau) \leq b + r\tau,
$$

because at most the stored $b$ tokens plus those refilled during the window can be spent. This single inequality is the contract a backend can capacity-plan against: worst-case instantaneous burst is $b$, worst-case sustained rate is $r$, and any intermediate window is bounded by the line between them. A fixed window of limit $L$ per period $T$ only bounds admissions by $2L$ over windows straddling a boundary and by $L$ elsewhere — a weaker, phase-dependent guarantee. The sliding-window counter estimates admissions in the trailing window as $\hat{A} = C_{\text{prev}}(1-f) + C_{\text{curr}}$, where $f$ is the fraction of the current window elapsed; its error versus the true sliding count is bounded by the previous window's non-uniformity, at most $C_{\text{prev}} \times \max(f, 1-f)$ in pathological arrival patterns, which is why it is near-exact for smooth traffic and merely good for adversarial bursts. GCRA expresses the same token-bucket bound with one timestamp: the theoretical arrival time advances by $1/r$ per admission, and a request is conforming if it arrives no earlier than $\text{TAT} - b/r$; the state is a single number, which matters when key count reaches tens of millions.

Cost-weighted limiting generalises the bound: if request $i$ spends $c_i$ tokens, then $\sum c_i \leq b + r\tau$ over any window, so the limiter bounds *work*, not count, provided $c_i$ honestly estimates downstream cost.

### Second worked example (hypothetical sensitivity analysis)

Hypothetical: an LLM-style API limits a tenant to $r = 20{,}000$ tokens/s of model work with burst $b = 100{,}000$. A short request costing 500 tokens can burst 200 at once; a long request costing 40,000 can burst only two, and sustained throughput is one such request every two seconds. Sensitivity to $b$: doubling $b$ to 200,000 doubles worst-case instantaneous work the backend must absorb from this tenant — if 500 tenants burst simultaneously after a deploy, aggregate burst work doubles from 50M to 100M tokens, which the serving fleet must either absorb or shed. Sensitivity to cost estimation: if output length is unknown at admission and estimated at 1,000 tokens but actually averages 3,000, the effective sustained rate is 60,000 tokens/s of real work against a 20,000 budget — the limiter is exact and the accounting is wrong. The fix is reserve-then-reconcile: spend an estimate at admission, then debit or refund the difference on completion, accepting that a tenant can briefly overdraw by the estimation error of in-flight requests. `Retry-After` also derives from the bucket: a rejected request with cost $c$ and current tokens $x$ should wait $(c-x)/r$ seconds, and sending that value (plus jitter guidance) measurably reduces retry collisions versus a fixed hint.

### Edge cases and failure analysis

A request whose cost exceeds bucket capacity can never be admitted — $c > b$ means waiting forever — so implementations must either cap cost, allow the bucket to go negative for oversized requests (borrowing against future refill), or reject with a distinct error; silently queueing it is the worst option. Clock behaviour matters: refill computed from wall-clock timestamps jumps when NTP steps the clock, so use monotonic time within a process and tolerate skew in shared state. Race conditions in naive read-modify-write limiters admit more than the bound under concurrency; the check-and-spend must be atomic (a Lua script, a CAS loop, or a single-threaded shard). Finally, limiters that count only successes let an attacker burn backend work with failing requests for free; count admissions, not successes, for protection limits.

### Decision rules and thresholds

- Default to token bucket (or GCRA at very high key cardinality); choose fixed windows only where a $2\times$ boundary burst is provably harmless.
- Set $r$ from the product quota and $b$ from backend burst absorption divided by the number of tenants that can burst together.
- Weight by cost whenever request costs vary by more than about $5\times$; reconcile estimates after completion.
- Return 429 with `Retry-After` computed from the deficit, $(c-x)/r$, not a constant.
- Expire idle keys and cap key cardinality; a limiter whose state grows unboundedly is a denial-of-service vector against itself.

### Sources

- [RFC 6585: Additional HTTP Status Codes (429 Too Many Requests)](https://www.rfc-editor.org/rfc/rfc6585.html)
- [IETF HTTPAPI: RateLimit Header Fields for HTTP (Internet-Draft)](https://datatracker.ietf.org/doc/draft-ietf-httpapi-ratelimit-headers/)

## Cheat sheet

- Token bucket: rate r + burst b, O(1) state, cost-weighted spending.
- Fixed window allows 2× burst at boundaries; sliding counter approximates smoothly.
- GCRA/leaky bucket: one timestamp per key, constant-rate metering.
- Always return 429 + Retry-After + limit headers.
- Layer limits: global, per-tenant, per-IP, per-expensive-endpoint.

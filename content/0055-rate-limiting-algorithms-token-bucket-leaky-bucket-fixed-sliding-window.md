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

## Cheat sheet

- Token bucket: rate r + burst b, O(1) state, cost-weighted spending.
- Fixed window allows 2× burst at boundaries; sliding counter approximates smoothly.
- GCRA/leaky bucket: one timestamp per key, constant-rate metering.
- Always return 429 + Retry-After + limit headers.
- Layer limits: global, per-tenant, per-IP, per-expensive-endpoint.

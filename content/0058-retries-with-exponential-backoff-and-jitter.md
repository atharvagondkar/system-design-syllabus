---
title: Retries with exponential backoff and jitter
group: 3 · Load balancing & traffic
order: 58
---

# Retries with exponential backoff and jitter

## Definition

Retries re-attempt a failed operation on the assumption the failure was transient; exponential backoff spaces attempts by doubling delays (base × 2^attempt), and jitter randomises those delays to desynchronise many clients retrying simultaneously. Together they are the standard client-side resilience pattern — and, misapplied, a load amplifier that turns a partial outage into a total one, because every retry is extra load on a system already failing under load.

## Intuition

A crowd pushing through a revolving door that has jammed: if everyone shoves again at the same rhythm, the jam worsens. Backoff is stepping back and waiting longer each time; jitter is everyone choosing slightly different moments to try again, so pressure spreads out instead of arriving in synchronised waves. The pattern works because most transient failures (a dropped packet, a restarting instance, a brief lock) clear in milliseconds to seconds — if the retry does not itself prevent recovery.

## Diagram

```text
Attempt 1 --fail--> wait ~100ms+jitter --> Attempt 2 --fail-->
   wait ~200ms+jitter --> Attempt 3 --> give up (deadline budget)
Retry only idempotent/keyed ops; cap attempts; jitter spreads retries
so a recovering dependency is not hit by a synchronised wave.
```

## How it works / Formal theory

Retry safety comes first: only idempotent operations may be retried automatically, or operations protected by idempotency keys. Retryable errors are timeouts, connection resets, 502/503/504, and 429 with Retry-After honoured; non-retryable are 400/401/403/404 and validation errors, where retrying just repeats the same answer. Attempt budgets should be small (2–4 total attempts) and bounded by the overall deadline — a retry that cannot finish before the caller's deadline is wasted load. Retry budgets as a proportion of traffic (e.g., retries capped at 10–20% of requests, Finagle-style) prevent pathological amplification when failure rates spike.

Backoff maths: delay = min(cap, base × 2^attempt), with base around 50–200 ms for intra-system calls and cap of a few seconds to tens of seconds depending on context. Full jitter (AWS Architecture Blog): sleep = random(0, min(cap, base × 2^attempt)); equal jitter and decorrelated jitter are variants. Full jitter spreads retries best and reduces total completion time in simulations versus no jitter, because synchronised retry waves are the dominant pathology. The amplification arithmetic is unforgiving: if every layer of a 4-hop call graph retries 3 times, the leaf can receive up to 3^4 = 81 attempts per user request during an outage — retry policy must be designed end-to-end, with retries at one layer only, usually the edge closest to the failure or the client with full context.

Server cooperation improves outcomes: 429/503 with Retry-After tells clients when to return; load shedding with explicit retryable signals beats timeouts, which are ambiguous (did it process?). Hedged requests — sending a second attempt after p95 latency elapses and taking the first response — cut tail latency for read-only idempotent calls at the cost of extra load, and belong only where capacity headroom exists. Metrics should track retry rate as a first-class signal; a rising retry fraction is an early outage indicator.

```text
delay_attempt = random(0, min(cap, base x 2^attempt))   (full jitter)
worst_case_amplification = attempts_per_layer ^ layers
retry only if: idempotent AND error retryable AND deadline budget remains
```

```text
Attempt 1 fail ─wait ~rand(0,100ms)─▶ attempt 2 fail ─wait ~rand(0,200ms)─▶ attempt 3
(many clients, jittered waits ─▶ retries spread, no synchronised wave)
```

## Worked example

Hypothetical: a dependency restart drops connections for 10 s while 5,000 clients each make requests. With immediate fixed 1 s retries and no jitter, retries arrive in synchronised 5,000-request waves each second, repeatedly knocking over the recovering service — a self-sustaining outage lasting minutes after the original fault cleared. With exponential backoff (base 100 ms, cap 5 s) and full jitter, the same clients spread attempts across each window; the recovering service sees a smooth ramp it can absorb, and success rates normalise within about 15 s in this hypothetical. Adding a retry budget of 20% of request volume caps worst-case extra load at 1,000 requests/s even if failure persists, forcing fast failure instead of amplification.

## Comparisons & trade-offs

| Strategy | Delay pattern | Synchronisation risk | Use |
|---|---|---|---|
| Immediate retry | None | Extreme | Almost never (single in-process retry) |
| Fixed delay | Constant | High — waves persist | Rarely justified |
| Exponential backoff | base×2^attempt, capped | Moderate | Minimum acceptable |
| Backoff + full jitter | random(0, backoff) | Low | Default for client retries |
| Hedged requests | Parallel after p95 delay | Load cost, no waves | Tail-latency-sensitive reads |

## Failure modes & traps

- Retrying non-idempotent operations without idempotency keys, creating duplicates exactly when the system is stressed.
- Every layer retrying independently, multiplying attempts exponentially toward the leaf services.
- No jitter, so thousands of clients retry in lockstep waves that keep a recovering service down.
- Retrying non-retryable errors (400/401) or ignoring Retry-After on 429/503.
- Unbounded attempts with no deadline check, generating load long after the user has given up.

## Interview follow-ups

**Q: How many retries is right?**

Usually 2–3 attempts total for synchronous calls, bounded by deadline and a retry budget proportional to traffic. More attempts help only if failures are independent and brief, which outages are not.

**Q: Why full jitter over equal jitter?**

Full jitter spreads attempts across the whole backoff window, minimising synchronisation; simulations and practice show lower completion times and less server load. Equal jitter keeps a guaranteed minimum wait when that matters.

**Q: Where in the stack should retries live?**

One layer, chosen deliberately — often the client or edge with deadline context, or the layer adjacent to a flaky dependency. Document it so other layers do not add their own.

**Q: How do retries interact with circuit breakers and shedding?**

Breakers stop retries into sustained failure; shedding returns fast retryable errors with Retry-After. Retries without those partners amplify incidents.

**Q: When are hedged requests worth it?**

Read-only, idempotent, tail-latency-critical calls with capacity headroom: fire a second attempt after ~p95 latency, take the first response, cancel the loser. Cap hedge rate like a retry budget.

## Deep dive — derivations, edge cases and decision rules

### Mechanism and capacity derivation

Retries convert a per-attempt failure probability into load. If each attempt fails independently with probability $p$ and a client makes up to $A$ attempts, the expected number of attempts per original request is

$$
E[\text{attempts}] = \sum_{i=0}^{A-1} p^i = \frac{1-p^A}{1-p},
$$

so at $p = 0.1$ and $A = 3$ the load multiplier is about $1.11$ — cheap insurance — while at $p = 0.5$ it is $1.75$, and as $p \to 1$ during an outage it approaches $A$, meaning the failing system receives $A$ times its normal load precisely when it can least afford it. Independence is the optimistic assumption: failures during overload are correlated with load itself, so retries raise $p$, which raises attempts, which raises load — a positive feedback loop whose fixed point can be total collapse. Retry budgets break the loop by capping retries as a fraction of recent request volume, bounding the multiplier regardless of $p$.

Backoff timing determines how retry load is distributed. With full jitter, the sleep before attempt $i$ is uniform on $[0, \min(\text{cap}, \text{base} \times 2^i)]$, so its expectation is half the cap for that attempt, and $N$ clients failing together spread their retries across the whole window instead of arriving in a synchronised spike of height $N$. The deadline constraint is an inequality that should be checked before every attempt: elapsed time plus worst-case attempt duration must remain inside the caller's deadline, otherwise the retry consumes server capacity for an answer nobody will read. Hedging trades load for tail latency: sending a second attempt after the p95 latency and taking the first response makes the effective latency the minimum of two draws, cutting the tail roughly to where the original distribution's square reaches the target percentile, at the cost of up to 5% extra load if hedged at p95 — but only while the dependency has headroom, since hedges during overload are retries with better branding.

### Second worked example (hypothetical sensitivity analysis)

Hypothetical: a service normally handles 10,000 requests/s. A dependency degradation raises attempt failure probability to $p = 0.4$. Clients configured with $A = 4$ attempts generate an expected multiplier of $1 + 0.4 + 0.16 + 0.064 \approx 1.62$, so offered load rises to about 16,200 requests/s against a system whose effective capacity has already fallen — plausibly pushing $p$ higher and spiralling. Sensitivity: capping at $A = 2$ bounds the multiplier at $1.4$ in this scenario and at $2$ in total outage; adding a retry budget of 10% of request volume bounds it at $1.1$ regardless of $A$ or $p$, at the price of some requests failing fast during incidents — which is the point. Timing sensitivity: with base 100 ms and full jitter, first retries from 10,000 simultaneously failed clients spread over $[0, 100]$ ms, an average added rate of 100,000/s for that tenth of a second if all retry — showing that jitter alone does not fix a too-small base; base must scale so that $N/\text{window}$ stays within the recovering system's spare capacity, or budgets must discard the excess. For server-directed pacing, honouring `Retry-After` with added jitter converts the server's capacity knowledge into client behaviour and beats any client-side guess.

### Edge cases and failure analysis

The ambiguous timeout is the fundamental edge case: the request may have been processed, so retrying a non-idempotent operation can duplicate charges, orders, or messages; idempotency keys with server-side deduplication storage are the standard resolution, and their retention must exceed the client's total retry horizon. Retrying on 429 without honouring `Retry-After` worsens the congestion that caused it. Retry storms also arise from layered retries — client, gateway, mesh, and service each retrying — multiplying attempts across layers; exactly one layer should own retries for a given call, ideally the one with deadline and idempotency context. Queue-based retries (dead-letter redrive) need poison-message handling or one bad payload retries forever.

### Decision rules and thresholds

- Retry only idempotent or idempotency-keyed operations, only on retryable errors, and only while deadline budget remains for a full attempt.
- Cap total attempts at 2–4 and enforce a retry budget around 10–20% of request volume per dependency.
- Use exponential backoff with full jitter; size the base so synchronised-failure retry rate fits spare capacity.
- One layer owns retries per call path; disable retries at other layers explicitly rather than by default.
- Honour `Retry-After`, and treat rising retry fraction as a paging-grade outage signal.

### Sources

- [AWS Architecture Blog: Exponential Backoff and Jitter](https://aws.amazon.com/blogs/architecture/exponential-backoff-and-jitter/)
- [gRPC: Retry Policy](https://grpc.io/docs/guides/retry/)

## Cheat sheet

- Retry only idempotent + retryable errors, inside deadline budget.
- Backoff base×2^attempt capped, plus full jitter — always jitter.
- Amplification = attempts^layers; retry at one layer, cap with budgets.
- Honour Retry-After; timeouts are ambiguous, explicit 503s are not.
- Track retry rate as an outage signal, not background noise.

---
title: Rate limiting and fairness for AI APIs
group: 15 · AI/ML system design
order: 296
---
# Rate limiting and fairness for AI APIs

> 15.1 LLM inference serving · Priority P1

## Definition

Rate limiting for AI APIs controls consumption of scarce GPU capacity using token-based quotas — requests per minute (RPM) and tokens per minute (TPM), split into input/output where costs differ — enforced per API key, tenant, and model, with fairness mechanisms that prevent one tenant from starving others under contention. Because request cost varies by orders of magnitude with prompt/output length, request-count limits alone are meaningless for LLM APIs.

## Intuition

A classic API request costs roughly constant compute; an LLM request costs whatever its tokens say — a 100k-token prompt with 4k output is thousands of chat messages. Fairness must therefore be denominated in tokens (and ultimately GPU-seconds), and admission control must happen before expensive prefill, with reservations reconciled against actual usage.

## Diagram

```
[API keys/tenants] --> [Token bucket: TPM/RPM, reserve output] --> [Queue]
        weighted fair queueing by tier; 429 + Retry-After when shed
```

## How it works / Formal theory

Mechanisms: token-bucket limiters per tenant/model (burst allowance plus sustained rate), concurrency caps (max in-flight requests/sequences), and queueing with priority tiers (paid vs free, interactive vs batch) under weighted fair queueing. Admission estimates cost upfront — prompt tokens known exactly after tokenisation, output reserved at requested max_tokens — then settles actuals:

```
token bucket: tokens_refill_rate = TPM/60 per sec; bucket cap = burst budget
admit if bucket >= est_cost(prompt + reserved_output); settle diff on completion
fair share under contention: tenant allocation proportional to weight,
  work-conserving (idle shares redistributed) via WFQ/virtual finish times
capacity guard: sum of sustained TPM quotas sold <= fleet token capacity x oversubscription
```

Oversubscription is deliberate: quotas sum beyond capacity assuming tenants do not all peak simultaneously, with queueing and 429s absorbing correlation spikes. Distributed enforcement uses Redis-backed counters or gateway-local buckets with periodic sync — exactness traded against latency; approximate limiting with small over-admission is acceptable if fleet headroom covers it. Retry guidance (`Retry-After`, jitter) prevents retry storms amplifying overload. Abuse dimensions beyond volume: prompt-stuffing to burn others' capacity, cache-pollution, and account farming to multiply quotas — identity and payment verification are part of the limiter system.

## Worked example

Hypothetical: API fleet sustains 10M output tokens/min at SLO. Tenants: enterprise tier guaranteed 40% capacity, standard 50%, free/batch 10% with preemption. A standard tenant quota: 200k TPM, 500 RPM, concurrency 50. Admission: request with 8k prompt + 2k reserved output debits 10k from bucket; completes at 600 output tokens, refunds 1.4k. Incident: one tenant's buggy loop fires max-length requests; bucket drains in seconds, subsequent requests get 429 with Retry-After, concurrency cap bounds its batch-slot share, other tenants unaffected — bulkhead works. Correlated spike (product launch across tenants): queues grow, batch tier shed first, interactive latency protected by priority scheduling, status communicated rather than silent timeouts. Metrics: 429 rate by tenant/tier, queue wait by priority, quota utilisation distribution feeding capacity sales decisions.

## Comparisons & trade-offs

| Mechanism | Fairness quality | Complexity | Notes |
| --- | --- | --- | --- |
| RPM only | Poor (cost-blind) | Trivial | Insufficient for LLMs |
| TPM token bucket | Good | Low | Industry standard |
| Concurrency caps | Protects batch slots | Low | Complement to TPM |
| Weighted fair queueing | Best under contention | Medium | Priority tiers done right |
| Dynamic pricing/congestion | Market fairness | High | Batch discounts as soft version |
| Per-tenant replica isolation | Absolute | Expensive | Enterprise/regulated tiers |

## Failure modes & traps

- **Output-token surprise**: admitting on prompt size only, then generations run to max_tokens and blow capacity; reserve output upfront.
- **Retry storms** after 429s without backoff guidance, multiplying load during incidents.
- **Quota oversell without correlation plan**: all tenants peak together (Monday morning, launch day) and SLOs collapse.
- **Head-of-line unfairness**: FCFS queue lets bulk batch jobs block interactive requests; priority classes required.
- **Limiter as bottleneck/SPOF**: central Redis on every request; local buckets with sync, fail-open vs fail-closed decided in advance.
- **Gaming**: splitting accounts/keys to multiply quotas; tie limits to billing identity.
- Long-context requests occupying KV cache disproportionately — token limits should weight context/KV occupancy, not just throughput.

## Interview follow-ups

**Q: Why TPM over RPM?** A: Cost scales with tokens; RPM lets one tenant consume 1000x another's compute within the same limit. Enforce both, TPM primary.
**Q: Estimate output tokens at admission how?** A: Reserve max_tokens or predicted length by task; settle actuals; penalise chronic over-reservation via bucket accounting.
**Q: Fairness when demand exceeds capacity?** A: Weighted fair queueing by tier, preempt batch, shed with 429 + Retry-After; never let FCFS decide.
**Q: Distributed limiter accuracy?** A: Gateway-local buckets with periodic reconciliation; bounded over-admission absorbed by headroom; exact global counting costs latency.
**Q: Free tier abuse controls?** A: Low TPM/concurrency, identity verification, model restrictions, queue deprioritisation, anomaly detection on key creation.

## Operational notes

Quota design also needs a self-service surface: tenants should see current TPM/RPM consumption, burst bucket state, and projected exhaustion before hitting limits, with alerts at eighty percent of sustained quota. Support teams need the same view to distinguish genuine growth from runaway loops. Transparent limits convert rate limiting from a mysterious failure into a capacity conversation, and the utilisation data feeds directly into fleet expansion and quota-sales decisions.

## Cheat sheet

- Limit tokens (TPM) and concurrency, not just requests; reserve output upfront, settle actuals.
- Token buckets for burst+sustained; WFQ/priority for fairness under contention.
- Oversubscribe quotas deliberately; plan for correlated peaks with shedding order.
- 429 + Retry-After + jitter; bulkheads per tenant/tier.
- Weight long-context KV occupancy; tie quotas to billing identity.
- Monitor 429s, queue wait by tier, quota utilisation for capacity sales.

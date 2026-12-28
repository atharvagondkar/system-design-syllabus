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

## Deep dive — derivations, edge cases and decision rules

A token bucket with refill rate $r$ and capacity $b$ admits a burst of $b$ instantly, then sustains $r$; over any window $T$, admitted work is at most $b + rT$. For LLM APIs the subtlety is that admitted work is estimated, not known: prompt tokens are exact, but output tokens are reserved at $max\_tokens$ and settled later, so the bucket temporarily over-debits tenants who reserve generously and under-debits those who reserve tightly and stream long. The reservation error acts like extra burst capacity, and if many tenants reserve 4,000 output tokens while averaging 400, effective admission is throttled tenfold below quota unless settlement refunds are prompt. Fairness under contention needs a different derivation: weighted fair queueing serves tenant $i$ at share $w_i / \sum w_j$ of capacity when all are backlogged, work-conserving when some are idle. The oversubscription ratio ties quotas to fleet:

$$\sum_i \mathrm{TPM}_i \le \kappa \cdot C_{\mathrm{fleet}}, \qquad \mathrm{share}_i = \frac{w_i}{\sum_j w_j} \cdot C_{\mathrm{fleet}}$$

where $\kappa > 1$ is deliberate oversubscription betting on uncorrelated peaks. The bet's risk is quantifiable: if tenant peaks were independent, aggregate demand variance grows slower than the mean, justifying $\kappa$ of 2–4 for many small tenants; for a few large enterprise tenants with synchronised business hours, peaks correlate and safe $\kappa$ approaches 1. Quota sales should therefore depend on tenant count and correlation, not a single global multiplier. Concurrency caps add a second dimension because a tenant can respect TPM while occupying batch slots with slow, long-context sequences whose KV footprint, not token rate, is the scarce resource.

Second quantified example (hypothetical): a fleet sustaining 6M tokens/min, sold as quotas to 300 standard tenants at 60k TPM each — 18M TPM of quota against 6M capacity, $\kappa = 3$. If each tenant independently peaks at full quota with probability 0.1 in a given minute, expected simultaneous demand is 1.8M TPM with standard deviation roughly $\sqrt{300 \times 0.1 \times 0.9} \times 60k \approx 312k$, so exceeding 6M is vanishingly unlikely and the oversubscription is safe. Sensitivity check: if a product launch correlates behaviour so peak probability rises to 0.4 for all tenants in the same hour, expected demand becomes 7.2M TPM, above capacity, and queueing plus 429s must shed about a sixth of demand — fairness weights decide who. If instead the same quota were sold to 6 enterprise tenants at 3M TPM each, a single tenant peaking consumes half the fleet, and $\kappa = 3$ is reckless; halving $\kappa$ to 1.5 for that segment costs quota revenue but protects SLOs. Doubling bucket burst capacity $b$ at fixed refill lets tenants absorb minute-level spikes but worsens instantaneous prefill load, trading queue smoothness for burst tolerance.

Edge cases beyond the usual list: clock skew across gateway nodes makes refill calculations drift, granting or denying tokens inconsistently at boundaries. Tokeniser changes between model versions alter what a token costs, so TPM quotas silently change real value after an upgrade. Streaming responses complicate settlement because a tenant can disconnect after generation but before accounting finalises, and the debit policy must be decided in advance. Priority inversion appears when a low-tier tenant's long requests already occupy KV cache and cannot be preempted cheaply for arriving enterprise traffic. Finally, rate-limit responses themselves leak information: precise Retry-After values let competitors infer fleet load, which some providers deliberately jitter or coarsen.

Decision rules: if tenant count is large and peaks are independent, then oversubscribe quotas aggressively because aggregation smooths demand; if a few tenants dominate, then cap $\kappa$ near 1 and sell guarantees explicitly. If output length variance is high, then reserve at requested maximum and refund fast, because admission without reservation invites capacity blowouts. If long-context traffic grows, then add KV-occupancy or concurrency limits alongside TPM, because token rate alone misses the binding resource. If 429 rates rise while fleet utilisation is moderate, then suspect reservation over-debit or bucket misconfiguration before adding capacity. If abuse arrives via account farming, then tie quotas to billing identity and payment verification, because per-key limits cannot fix multiplied identities.

### Sources

- [RFC 6585: Additional HTTP Status Codes (429 Too Many Requests)](https://www.rfc-editor.org/rfc/rfc6585)
- [RFC 9110: HTTP Semantics](https://www.rfc-editor.org/rfc/rfc9110)

## Cheat sheet

- Limit tokens (TPM) and concurrency, not just requests; reserve output upfront, settle actuals.
- Token buckets for burst+sustained; WFQ/priority for fairness under contention.
- Oversubscribe quotas deliberately; plan for correlated peaks with shedding order.
- 429 + Retry-After + jitter; bulkheads per tenant/tier.
- Weight long-context KV occupancy; tie quotas to billing identity.
- Monitor 429s, queue wait by tier, quota utilisation for capacity sales.

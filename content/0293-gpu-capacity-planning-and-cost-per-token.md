---
title: GPU capacity planning and cost per token
group: 15 · AI/ML system design
order: 293
---
# GPU capacity planning and cost per token

> 15.1 LLM inference serving · Priority P0

## Definition

GPU capacity planning for LLM serving translates demand — requests, prompt tokens, output tokens, latency SLOs — into a GPU fleet size and shape, and cost per token translates that fleet back into unit economics for pricing and routing decisions. It is where inference architecture meets the P&L: tokens per second per GPU at a stated latency SLO is the fundamental productivity metric, and utilisation over time decides whether self-hosting beats API pricing.

## Intuition

GPUs are expensive, scarce, and billed by the hour whether busy or idle; tokens are what customers value. The intuition is factory economics: fixed-cost machines, variable demand, throughput per machine constrained by latency promises. Every architectural choice — quantisation, batching, routing, caching — ultimately prices out as cost per million tokens at SLO.

## Diagram

```
[Demand: req/s x tokens] --> [GPUs = demand / tokens-per-GPU-at-SLO]
        x headroom 1.3-2x  -->  [Cost per 1M tokens]
```

## How it works / Formal theory

Build the model bottom-up. Demand: request rate λ, prompt tokens P, output tokens O (distributions, not just means). Supply per GPU: prefill tokens/s and decode tokens/s measured at your SLO (TPOT/TTFT targets), because throughput without latency constraint is meaningless — batching harder always raises tokens/s while wrecking TPOT.

```
decode GPUs >= lambda x O / decode_tokens_per_s_per_GPU_at_SLO
prefill GPUs >= lambda x P / prefill_tokens_per_s_per_GPU
fleet = max(...) for colocated, sum for disaggregated; x headroom (1.3-2x)
cost per 1M output tokens = GPU_hourly_cost x fleet_hours
                            / tokens_produced_in_period x 1e6
utilisation = busy token capacity used / provisioned; idle fleet still bills
```

Utilisation is the swing factor: peak-provisioned fleets running at 30% average utilisation triple effective cost per token versus the benchmark number. Levers: autoscaling (limited by model-load time and GPU availability), spot/preemptible capacity for batch tiers, multi-model packing, routing easy traffic to small models, prompt caching cutting prefill, and demand shaping (batch APIs at discount for delay-tolerant work). Reserved vs on-demand vs spot pricing spreads of 2–4x make procurement part of architecture. Queueing headroom: running at >80% utilisation makes queue wait explode under variance (Kingman's formula intuition), so SLO fleets target 50–70% peak utilisation.

## Worked example

Hypothetical: product needs 1,000 req/s peak, mean P=1,000, O=400. Decode demand 400k tokens/s; per-GPU decode at TPOT SLO measured 2,000 tokens/s → 200 GPUs. Prefill demand 1M tokens/s at 20k/GPU → 50 GPUs. Colocated fleet governed by combined load and KV memory: plan 240 GPUs with headroom. At a hypothetical $2.50/GPU-hour reserved, peak fleet costs $600/hour. If average utilisation over 24 h is 45% and autoscaling trims night fleet, effective production ≈ 400k × 0.45 avg-equivalent… cost per 1M output tokens ≈ $600 / (400k×3600×0.45 /1e6) ≈ $600/648 ≈ $0.93 per 1M output tokens, plus prompt-token processing, networking, and platform overhead. Compare managed API at a hypothetical $3 per 1M output tokens: self-hosting wins at this scale/utilisation, loses if utilisation drops below ~15% or volume is 10x smaller. The sensitivity table, not the point estimate, is the decision tool.

## Comparisons & trade-offs

| Lever | Cost effect | Risk/trade |
| --- | --- | --- |
| Larger batch | ↑ tokens/s/GPU | TPOT/TTFT degradation |
| Quantisation FP8/INT4 | 1.5–3x throughput | Quality eval burden |
| Prompt/prefix caching | Cuts prefill cost | Cache memory, routing affinity |
| Small-model routing | 5–20x cheaper per token | Quality guardrails per route |
| Spot capacity | 50–70% cheaper GPUs | Preemption, batch tiers only |
| Batch/delayed API | Fills idle valleys | Latency-tolerant demand needed |
| Managed API | Zero idle cost | Per-token margin to provider |

## Failure modes & traps

- **Benchmark throughput at unrealistic batch/latency** feeding capacity plans that miss SLO on day one.
- **Mean-based sizing**: p95 prompt/output lengths and peak-hour factors drive fleets; means under-provision.
- **Utilisation fantasy**: assuming 90% average utilisation on diurnal consumer traffic.
- **Ignoring KV-memory limits**: compute says batch 128, memory says 32; fleet maths must satisfy both.
- **GPU supply risk**: capacity not actually obtainable in needed region/timeline; reservations and multi-region plans are architecture.
- Cost per token quoted without allocating idle, redundancy, and platform team overhead.

## Interview follow-ups

**Q: Self-host vs API — decision framework?** A: Volume × utilisation vs per-token price, latency/control needs, GPU supply, team capability; compute break-even utilisation and sensitivity.
**Q: How do you forecast demand for a launch?** A: Scenario bands (p50/p90), warm pool plus queueing degradation plan, rate limits as safety valve, rapid autoscale within obtainable capacity.
**Q: Reduce cost per token 50% — levers in order?** A: Measure first: batching/SLO tuning, prefix caching, quantisation, small-model routing, spot/batch tiers, procurement. Each with quality/latency guardrail.
**Q: Why not run at 95% utilisation?** A: Queue wait variance explodes near saturation; SLO breaches and retry storms cost more than headroom.
**Q: Pricing a token API from cost model?** A: Cost per token by model/tier at target utilisation, margin, abuse/rate-limit assumptions, batch discount reflecting valley-filling value.

## Operational notes

Forecasting should separate committed demand from speculative growth: reserve capacity for the committed base, cover growth with on-demand or provider overflow, and revisit monthly as utilisation data arrives. Token-length distributions per feature belong in the forecast model, since a prompt-template change adding five hundred tokens to every request is a capacity event indistinguishable from traffic growth. Finance, product, and platform should review cost per successful task, not only cost per token, to avoid optimising cheap failures.

## Deep dive — derivations, edge cases and decision rules

Capacity planning is queueing theory wearing a finance hat. Model a replica pool as servers with utilisation $\rho$; Kingman's approximation says mean queue wait scales as $\frac{\rho}{1-\rho}$ times a variability term depending on arrival and service-time variance. The nonlinearity is the point: moving from $\rho = 0.5$ to $0.8$ multiplies the waiting factor from 1 to 4, and from 0.8 to 0.95 multiplies it again by about 4.75, so the last slice of utilisation is bought with disproportionate latency. LLM service times are unusually variable because output length varies by orders of magnitude, inflating the variability term beyond classic web services. Fleet size therefore follows from a target $\rho$ at peak, not from average load:

$$G = \frac{\lambda \cdot E[O]}{r_{\mathrm{GPU}} \cdot \rho_{\mathrm{target}}}, \qquad C_{\mathrm{1M}} = \frac{G \cdot p_{\mathrm{hour}}}{\lambda \cdot E[O] \cdot 3600 / 10^{6}}$$

where $\lambda$ is request rate, $E[O]$ mean output tokens, $r_{\mathrm{GPU}}$ decode tokens per second per GPU at SLO, and $p_{\mathrm{hour}}$ the fully loaded GPU-hour price. Note what cancels: cost per token depends on $p_{\mathrm{hour}}/(r_{\mathrm{GPU}} \rho_{\mathrm{effective}})$, so a GPU twice as fast at twice the price is no cheaper, and raising effective utilisation through batch-tier valley filling is mathematically identical to a faster GPU. This is why procurement, scheduling, and architecture are one equation, and why quoting tokens per second without the $\rho$ at which latency held is meaningless.

Second quantified example (hypothetical): a legal-document assistant at 120 requests/s peak, mean prompt 9,000 tokens, mean output 700 tokens. Decode demand is 84,000 tokens/s; at a hypothetical 1,400 tokens/s per GPU at TPOT SLO and $\rho_{\mathrm{target}} = 0.65$, decode needs about 92 GPUs. Prefill demand is 1.08M tokens/s; at 16,000 tokens/s per GPU and the same utilisation target, about 104 GPUs — prefill, not decode, sizes this fleet, the opposite of chat workloads. At a hypothetical $3.10 per GPU-hour fully loaded, peak fleet of roughly 196 GPUs (disaggregated) costs about $608/hour; if diurnal average utilisation of provisioned capacity is 38%, effective cost is near $608 / (84{,}000 \times 3600 \times 0.38 / 10^{6}) \approx \$5.29$ per million output tokens before platform overhead. Sensitivity check: if prompt length halves through better retrieval trimming, prefill GPUs fall to about 52 and cost per million drops by roughly a quarter; if output length doubles instead, decode doubles and cost per token stays similar but total spend doubles — a distinction finance reviews often blur. If average utilisation rises to 60% via overnight batch summarisation, cost per million falls to about $3.35 with no new hardware.

Edge cases beyond the usual list: token-length distributions are heavy-tailed, so a small fraction of 100k-context requests can consume KV memory and prefill capacity far beyond their request share; capacity models need length-bucketed demand, not means. Model upgrades change $r_{\mathrm{GPU}}$ and tokeniser fertility simultaneously, invalidating last quarter's cost per token in both directions. Reserved capacity creates stranded-cost risk when a better model makes the reserved GPU generation uncompetitive mid-commitment. Multi-region redundancy multiplies fleet for availability while utilisation accounting often pretends it is productive capacity. Finally, retries and agent loops multiply effective $\lambda$ invisibly: one user task spawning twelve model calls breaks forecasts built on user requests.

Decision rules: if peak-to-average ratio exceeds about 3:1, then buy elasticity (autoscaling, spot, API overflow) rather than peak-sized reserved fleet, because idle hours dominate unit cost. If prefill sizes the fleet, then invest in prefix caching and prompt trimming before more GPUs, because prompt tokens are the binding input. If $\rho$ at peak must exceed 0.8 to meet budget, then relax SLO, add a batch tier, or shed load explicitly, because queueing delay will otherwise make the decision chaotically. If a faster GPU generation offers proportional price, then evaluate it on KV capacity and latency, not cost per token, because the throughput term cancels. If utilisation is below the break-even against managed API pricing for two consecutive months, then shift marginal traffic to the API and shrink reservations, because self-hosting economics are utilisation economics.

### Sources

- [Google SRE Book: Introduction — demand forecasting and capacity planning](https://sre.google/sre-book/introduction/)
- [Google SRE Book: Addressing Cascading Failures](https://sre.google/sre-book/addressing-cascading-failures/)

## Cheat sheet

- Tokens/s/GPU at SLO is the unit of productivity; latency-free benchmarks mislead.
- Fleet = max(prefill, decode, KV-memory) constraints × headroom; utilisation decides economics.
- Cost/1M tokens = fleet hourly cost ÷ tokens/hour actually produced.
- Target 50–70% peak utilisation for SLO tiers; fill valleys with batch work.
- Levers: batching, caching, quantisation, routing, spot, procurement.
- Present sensitivity to utilisation and token-length distributions.

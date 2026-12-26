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

## Cheat sheet

- Tokens/s/GPU at SLO is the unit of productivity; latency-free benchmarks mislead.
- Fleet = max(prefill, decode, KV-memory) constraints × headroom; utilisation decides economics.
- Cost/1M tokens = fleet hourly cost ÷ tokens/hour actually produced.
- Target 50–70% peak utilisation for SLO tiers; fill valleys with batch work.
- Levers: batching, caching, quantisation, routing, spot, procurement.
- Present sensitivity to utilisation and token-length distributions.

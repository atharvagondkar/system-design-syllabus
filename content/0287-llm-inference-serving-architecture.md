---
title: LLM inference serving architecture
group: 15 · AI/ML system design
order: 287
---
# LLM inference serving architecture

> 15.1 LLM inference serving · Priority P0

## Definition

LLM inference serving is the system that turns prompts into generated tokens at scale: an API gateway handling auth, rate limits, and streaming; a router/scheduler assigning requests to GPU workers; and inference engines (vLLM, TensorRT-LLM, SGLang) running transformer forward passes with continuous batching and KV-cache management. Unlike classic web services, the scarce resource is GPU memory and memory bandwidth, requests have wildly variable cost (prompt length × output length), and latency decomposes into time-to-first-token (TTFT) and time-per-output-token (TPOT).

## Intuition

A transformer generates one token per forward pass, re-reading all model weights each time. Serving is therefore a batching and memory game: pack many sequences into each forward pass so weight reads are amortised, and manage the KV cache — the per-sequence memory of past tokens — so long contexts do not evict everyone else. The architecture exists to keep GPUs saturated with useful tokens while honouring per-request latency SLOs.

## Diagram

```
[Request] --> [Gateway: auth, routing] --> [Scheduler: batching]
                                              |
                                              v
                                    [GPU engine: prefill + decode]
                                              |
                                    [Stream tokens back: SSE]
```

## How it works / Formal theory

Request lifecycle: gateway authenticates, meters tokens, applies rate limits; router picks a worker by load, model, and prefix-cache affinity; engine schedules prefill (processing the prompt, compute-bound) then decode steps (one token per sequence per step, memory-bandwidth-bound), streaming tokens back via SSE. Core quantities:

```
TTFT = queue wait + prefill time;  TPOT = decode step time per token
total latency = TTFT + output_tokens x TPOT
KV cache bytes/token = 2 (K,V) x layers x kv_heads x head_dim x bytes/elem
throughput ceiling (decode) ~= memory_bandwidth / weight_bytes x batch_size
  e.g. 3 TB/s HBM, 140 GB weights (70B FP16): ~21 steps/s at batch 1,
  each step yields batch_size tokens
```

Fleet design: model parallelism choices (tensor parallel across GPUs for large models, pipeline parallel across nodes), replica count from token throughput demand, autoscaling on queue depth and KV-cache utilisation rather than CPU. Queueing discipline matters: first-come-first-served lets one 100k-token prompt head-of-line block hundreds of chat requests; production schedulers chunk prefill and prioritise by SLO class. Multi-tenancy adds per-tenant token quotas, fairness, and isolation of noisy neighbours. Observability is token-native: TTFT/TPOT percentiles, tokens/s/GPU, cache hit rate, queue wait, preemption count.

## Worked example

Hypothetical: chat product, 2,000 requests/s peak, mean prompt 800 tokens, mean output 300 tokens, 70B model in FP8 (~70 GB weights) on H100-class GPUs (80 GB HBM, ~3 TB/s). Decode demand = 2,000 × 300 = 600k output tokens/s. If one GPU sustains, hypothetically, 3,000 output tokens/s at target TPOT (batch ~64, step time ~21 ms), decode alone needs 200 GPUs; prefill demand = 2,000 × 800 = 1.6M prompt tokens/s, at a hypothetical 20k tokens/s/GPU prefill rate another 80 GPUs of compute — in practice shared fleet with headroom and queueing, so plan ~300 GPUs at peak with autoscaling down off-peak. KV cache check: 70B-class model ≈ 0.3 MB/token FP16 KV (architecture-dependent); 64 sequences × 1,100 tokens ≈ 21 GB — fits beside 70 GB FP8 weights only with quantised KV or smaller batch, which is exactly the trade the scheduler negotiates continuously.

## Comparisons & trade-offs

| Choice | Pros | Cons | Fits |
| --- | --- | --- | --- |
| Self-hosted vLLM fleet | Cost control, customisation | GPU ops, capacity risk | Steady high volume |
| Managed API (provider) | Zero ops, elastic | Per-token price, lock-in | Spiky, early stage |
| Serverless GPU endpoints | Scale to zero | Cold starts, weight loading | Intermittent models |
| Tensor parallelism | Fits/latency for big models | Interconnect-sensitive | 70B+ low latency |
| Disaggregated prefill/decode | Independent scaling | KV transfer complexity | Large-scale, mixed workloads |

## Failure modes & traps

- **Head-of-line blocking**: giant prompts stall decode for everyone; chunked prefill and admission control by token budget.
- **KV-cache exhaustion**: long contexts evict/preempt sequences, recompute storms follow; cap context, price by tokens, monitor cache utilisation.
- **Autoscaling on CPU/request count** instead of queue depth and token backlog — GPU signals are the truth.
- **Cold model loading**: weights are tens of GB; new replicas take minutes, so scale ahead of demand curves, keep warm pools.
- **Unbounded generation**: no max-token or timeout enforcement lets one request monopolise a batch slot; enforce budgets and cancellation propagation.
- **Ignoring prefix-cache locality** in routing, recomputing shared system prompts on every request.
- Capacity planned on average tokens while p95 prompt/output lengths drive the real load.

## Interview follow-ups

**Q: TTFT vs TPOT — optimise which?** A: Interactive chat feels TTFT first, then streaming smoothness (TPOT); batch jobs care about total throughput. State SLOs for both and design scheduling around them.
**Q: How do you scale to 10x traffic?** A: More replicas, larger batch within latency budget, quantisation, prefix caching, model routing to smaller models for easy requests — in cost order.
**Q: One tenant floods the API. Controls?** A: Token-based rate limits (TPM/RPM), per-tenant concurrency caps, priority queues with fairness, circuit breakers.
**Q: Why is decode memory-bound but prefill compute-bound?** A: Decode reads all weights per token for tiny matrix-vector work; prefill processes many prompt tokens in parallel matrix-matrix multiplies that saturate FLOPs.
**Q: GPU failure mid-generation?** A: Requests on that replica fail or restart elsewhere; streaming clients see interruption — retry policy and partial-output handling must be designed, not improvised.

## Cheat sheet

- Latency = queue + prefill (TTFT) + output_tokens × TPOT; SLO both parts.
- Decode is bandwidth-bound: batching amortises weight reads; KV cache is the memory constraint.
- KV bytes/token = 2 × layers × kv_heads × head_dim × dtype bytes.
- Schedule by token budget, chunk long prefills, route for prefix-cache affinity.
- Autoscale on queue depth/KV utilisation; warm pools beat cold weight loads.
- Meter and limit by tokens, not requests; enforce max output and cancellation.

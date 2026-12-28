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

## Deep dive — derivations, edge cases and decision rules

The roofline model separates prefill from decode cleanly. A forward pass performs about $2P$ FLOPs per token for $P$ parameters. Decode processes one token per sequence, so arithmetic intensity is roughly $2P$ FLOPs against $P$ weight elements read from HBM — about 1 FLOP per byte at FP16 — far below the ridge point of modern GPUs, hence bandwidth-bound: step time is approximately weight bytes divided by HBM bandwidth, nearly independent of batch size until compute catches up. Prefill processes hundreds of prompt tokens per sequence in parallel, raising intensity by the prompt length and saturating FLOPs instead. KV cache sets the concurrency ceiling: memory left after weights, divided by KV bytes per token and sequence length, caps resident sequences, and that cap, not FLOPs, usually binds first for long contexts.

$$
t_{\text{decode step}} \approx \frac{\text{weight bytes}}{\text{HBM bandwidth}}, \qquad B_{\max} \approx \frac{M_{\text{GPU}} - M_{\text{weights}} - M_{\text{overhead}}}{L \times b_{\text{KV/token}}}
$$

where $L$ is sequence length and $b_{\text{KV/token}}$ the per-token KV footprint. Quantisation moves both terms: FP8 weights halve the numerator of step time and free HBM for KV, while KV quantisation shrinks the denominator of $B_{\max}$, so precision choices are capacity decisions as much as quality decisions. Prefix caching changes effective prefill work: a shared system prompt of $s$ tokens reused across requests converts repeated prefill into a cache lookup, but only if routing sends those requests to replicas holding the prefix.

**Second example (hypothetical).** A 32B-parameter model served in FP8 occupies about 32 GB of weights on an 80 GB GPU, leaving roughly 44 GB for KV cache after overhead. Suppose the architecture's KV footprint is 0.20 MB per token in FP16; at sequence length 4,096 each resident sequence needs about 0.82 GB, so $B_{\max} \approx 44 / 0.82 \approx 54$ sequences. Decode step time at 3 TB/s HBM is about $32\,\text{GB} / 3\,\text{TB/s} \approx 10.7$ ms before overheads, giving a theoretical ceiling near $54 / 0.0107 \approx 5{,}000$ output tokens per second if the batch stays full. Sensitivity check: doubling context to 8,192 tokens halves resident sequences to about 27 and roughly halves token throughput at the same step time, which is why long-context traffic must be priced and pooled separately; halving KV precision to FP8 doubles $B_{\max}$ back to about 108 at the longer context, at some quality risk that must be measured, not assumed. If weights were FP16 instead of FP8, weight memory doubles to 64 GB, KV space collapses to about 12 GB, and $B_{\max}$ falls below 15 — quantisation here is the difference between a viable replica and a demonstration.

Edge cases beyond head-of-line blocking: prefix-cache timing side channels, where response latency reveals whether another tenant's prompt prefix was cached, a real concern for multi-tenant serving of sensitive prompts; speculative decoding acceptance rates collapsing on certain domains, so the draft model adds overhead exactly where traffic is hardest; KV memory fragmentation from variable sequence lengths, where free memory exists but not in usable blocks without paged allocation; tokenizer and detokenizer CPU cost becoming the bottleneck at high request rates with short prompts; client disconnects and streaming backpressure, where generation continues for an audience of nobody unless cancellation propagates into the scheduler; and LoRA adapter switching, where many adapters per replica fragment batching because sequences with different adapters cannot always share kernels efficiently.

Decision rules: if context lengths vary by orders of magnitude, then pool or route by length class, because $B_{\max}$ is set by the longest residents and short requests subsidise them. If TPOT SLO is tight, then cap batch below the throughput optimum, because step time is flat only until compute saturation, after which latency degrades for everyone. If system prompts are long and shared, then route for prefix-cache affinity and measure hit rate, because prefill saved is capacity returned. If demand is spiky and cold starts take minutes, then keep warm capacity for the predictable component and burst to managed APIs, because autoscaling cannot load tens of gigabytes instantly. If a tenant's prompts are sensitive, then disable cross-tenant prefix sharing for them, because latency side channels are a confidentiality leak, not a performance feature.

### Sources

- [Kwon et al. — Efficient memory management for large language model serving with PagedAttention (vLLM)](https://arxiv.org/abs/2309.06180)
- [vLLM documentation — serving and scheduling](https://docs.vllm.ai/en/latest/)

## Cheat sheet

- Latency = queue + prefill (TTFT) + output_tokens × TPOT; SLO both parts.
- Decode is bandwidth-bound: batching amortises weight reads; KV cache is the memory constraint.
- KV bytes/token = 2 × layers × kv_heads × head_dim × dtype bytes.
- Schedule by token budget, chunk long prefills, route for prefix-cache affinity.
- Autoscale on queue depth/KV utilisation; warm pools beat cold weight loads.
- Meter and limit by tokens, not requests; enforce max output and cancellation.

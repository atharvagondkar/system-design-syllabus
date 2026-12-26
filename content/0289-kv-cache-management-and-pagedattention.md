---
title: KV cache management and PagedAttention
group: 15 · AI/ML system design
order: 289
---
# KV cache management and PagedAttention

> 15.1 LLM inference serving · Priority P0

## Definition

The KV cache stores key and value tensors for every token already processed, so generating each new token attends over cached history instead of recomputing the whole sequence. PagedAttention (vLLM) manages this cache like virtual memory: fixed-size blocks (pages) of tokens, allocated on demand, mapped through a block table per sequence, shareable copy-on-write for common prefixes. It eliminates the memory fragmentation and over-reservation that previously wasted most of GPU memory and capped batch sizes.

## Intuition

Without paging, serving systems reserved contiguous KV space for each sequence's maximum possible length — like malloc'ing worst-case buffers — wasting 60–80% of cache memory to fragmentation and unused reservation. Paging applies the OS insight: allocate small blocks as sequences actually grow, share blocks for shared prefixes (system prompts, few-shot examples, beam branches), and free blocks the moment sequences finish. Memory efficiency converts directly into larger batches and higher throughput.

## Diagram

```
[Sequence] --> [Block table] --> [KV blocks: paged, shared prefixes]
   waste bounded to last block; copy-on-write for shared prefix
```

## How it works / Formal theory

Cache size per token is architecture-determined:

```
kv_bytes_per_token = 2 x num_layers x num_kv_heads x head_dim x dtype_bytes
Llama-3-70B-class: 2 x 80 x 8 x 128 x 2B = 327,680 B ~= 0.31 MB/token
  (GQA: 8 KV heads vs 64 query heads is what keeps this survivable)
sequence of 4k tokens ~= 1.25 GB; 32 such sequences ~= 40 GB
block size typical: 16 tokens/block; block table maps logical -> physical
```

Attention kernels read K/V through the block table, gathering non-contiguous blocks. **Prefix caching** hashes block contents; identical prefix blocks across requests (shared system prompt, document context) are reused, skipping prefill compute for those tokens — hit rates on system-prompt-heavy workloads can remove most prefill cost. Copy-on-write handles divergence: shared block is copied only when a sequence appends into it. When blocks run out, scheduler preempts lowest-priority sequences (recompute or swap). Quantised KV (FP8/INT8) halves/quarters footprint at some quality risk, especially for long contexts. Multi-query/grouped-query attention (MQA/GQA) and MLA-style latent compression are model-architecture answers to the same memory pressure.

## Worked example

Hypothetical: 70B model FP8 weights ≈ 70 GB on an 80 GB GPU leaves ~8 GB for KV after activations — at 0.31 MB/token that is only ~26k tokens total cache, e.g. 13 sequences of 2k context. That fleet math forces choices: tensor-parallel across 2 GPUs (weights 35 GB each, KV room ~40 GB each, cache sharded by layer/head), or FP8 KV cache (0.16 MB/token, double capacity), or a smaller model. With paging + prefix caching on a workload where every request shares a 1,500-token system prompt: the shared prefix occupies blocks once (~0.47 GB) instead of per sequence; 32 concurrent sequences save ~14 GB and skip 1,500 tokens of prefill each — TTFT and throughput both improve materially. These are the calculations interviewers want to hear before any architecture boxes.

## Comparisons & trade-offs

| Approach | Memory waste | Sharing | Complexity | Notes |
| --- | --- | --- | --- | --- |
| Contiguous pre-allocation | 60–80% | None | Low | Pre-vLLM baseline |
| PagedAttention blocks | <4% (last block) | Prefix, CoW | Kernel-level | vLLM standard |
| Radix-tree prefix cache | Low | Fine-grained prefix reuse | Higher | SGLang approach |
| FP8/INT8 KV | Halved/quartered | Same | Quality validation | Long-context enabler |
| CPU offload of KV | GPU freed | — | Bandwidth-bound | Overflow tier |

## Failure modes & traps

- **Cache exhaustion under long contexts**: a few 100k-token requests evict everyone; admission control by token budget and per-tenant cache quotas.
- **Prefix-cache poisoning/isolation**: shared blocks must never leak across tenants in observable ways (timing side channels); some deployments disable cross-tenant sharing for sensitive workloads.
- **Block-size trade-offs**: tiny blocks raise metadata/kernel overhead; huge blocks reintroduce internal fragmentation.
- **Preemption storms**: over-admission causes recompute loops; watermark headroom on free blocks.
- **Quantised KV quality drift** on long-context reasoning, unmeasured until users complain; eval per context length.
- Forgetting activation/workspace memory in capacity maths and OOMing at peak batch.

## Interview follow-ups

**Q: Derive KV cache size for a given model.** A: 2 × layers × KV heads × head dim × dtype bytes per token; multiply by context and concurrency; compare with HBM left after weights. GQA head count is the key input.
**Q: How does prefix caching save compute, not just memory?** A: Cached prefix blocks mean prefill skips those tokens entirely; only the uncached suffix is processed, cutting TTFT proportionally.
**Q: Paging vs contiguous — what exactly was wasted before?** A: Internal fragmentation from max-length reservation plus external fragmentation from variable allocations; paging bounds waste to the last block per sequence.
**Q: Cache full, new request arrives. Policy?** A: Queue it, preempt lower priority, or reject with backpressure — by SLO class; never OOM the engine.
**Q: Beam search / parallel sampling memory?** A: Branches share prefix blocks copy-on-write; memory grows with divergent suffixes only.

## Operational notes

Cache observability deserves first-class metrics: block utilisation, prefix hit rate, preemption count, and evictions by tenant. A falling prefix hit rate after a prompt-template change is an early warning that costs will rise before finance notices. Capacity planning should also reserve headroom blocks for bursty long-context requests; running the cache at one hundred percent utilisation guarantees preemption exactly when traffic peaks, converting a memory shortage into recompute storms and latency spikes.

## Cheat sheet

- KV/token = 2 × layers × kv_heads × head_dim × bytes; 70B GQA ≈ 0.31 MB/token FP16.
- Paged blocks (e.g. 16 tokens) + block table: waste <4%, share prefixes CoW.
- Prefix caching skips prefill compute for shared prompts — route for affinity.
- Capacity: weights + KV + activations ≤ HBM; solve for max concurrency × context.
- FP8 KV and GQA/MLA shrink footprint; validate quality at long context.
- Admission control and preemption policy prevent cache-exhaustion collapse.

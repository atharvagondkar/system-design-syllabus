---
title: Multi-LoRA serving, multimodal/pooling serving and OpenAI-compatible APIs
group: 17 · Latest AI systems design
order: 407
---
# Multi-LoRA serving, multimodal/pooling serving and OpenAI-compatible APIs

## Definition
Multi-LoRA serving hosts many LoRA adapters — small low-rank weight deltas fine-tuned for tasks, tenants or styles — on one base model deployment, swapping or batching adapters per request. Multimodal serving handles image/audio/video inputs through encoders feeding the language model; pooling serving runs embedding/classification models that output vectors or scores rather than generated text. OpenAI-compatible APIs expose chat/completions/embeddings endpoints matching the de-facto standard interface so clients and tooling work unchanged across providers and self-hosted engines.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| many LoRA adapters |     | multi-LoRA serving |     | OpenAI-compatible  |
|                    | --> |                    | --> | API                |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- multimodal pooling ----+
```

## Intuition
Fine-tuning per tenant or task used to mean a full model deployment each — ruinous at hundreds of variants. LoRA adapters are megabytes, not gigabytes: one base model plus a library of adapters turns variant management into cache management. Similarly, one serving platform should handle generation, embeddings and multimodal inputs behind one API surface, because applications compose all three.

## How it works / Formal theory
LoRA mechanics: adapter adds low-rank matrices (rank r typically 8–64) to selected linear layers; serving either merges adapter into base weights (fast inference, one adapter per replica) or applies adapters dynamically in batched kernels (multiple adapters per batch, punica-style segmented operations). Dynamic multi-LoRA: adapters loaded into GPU memory on demand with an LRU cache, requests grouped by adapter where possible, base model weights shared. Costs: adapter cache misses (load latency), kernel efficiency vs merged, memory for adapter pool, and scheduling fairness across tenants. Versioning and isolation: adapter identity is part of cache keys (prefix cache, routing), and tenant adapters must never serve another tenant's requests.

Multimodal serving: encoders (vision tower, audio encoder) convert inputs to embeddings projected into the LM's space; image token counts can dominate prefill (hundreds–thousands of tokens per image), so preprocessing, resizing policy, encoder batching and possibly encode disaggregation matter. Caching image embeddings for repeated images mirrors prefix caching.

Pooling serving: embedding models run encoder-style forward passes with pooling (mean/CLS/last-token) and normalisation; throughput-optimised batching by token count, no decode loop, different SLOs (requests/sec, p95 latency at batch). Rerankers/classifiers are similar cross-encoder workloads. Colocating pooling with generation on shared GPUs requires isolation so embedding bursts do not stall chat TPOT.

OpenAI-compatible API surface: /v1/chat/completions, /v1/completions, /v1/embeddings, tool calling, streaming SSE, structured outputs, usage accounting. Compatibility is a spectrum: field-level quirks (logprobs, seed, tool-choice semantics, error formats) break clients; contract tests against reference behaviour and explicit documentation of deviations are the discipline.

```
adapter economics: base model shared; marginal tenant cost ≈ adapter MBs + cache slot
routing key = (base_model, adapter_id, adapter_version)
```

## Worked example
Hypothetical: a SaaS platform offers per-customer tone/policy fine-tunes. Merged-adapter replicas would need 300 deployments; multi-LoRA serving runs 6 replicas of the base model with a 40-adapter GPU cache (hot set) and CPU-tier adapter store. Cache hit rate 93% after tenant-aware routing; miss adds ~180ms load latency, hidden by prefill overlap. Cost per tenant falls ~85% vs dedicated replicas. The same platform serves embeddings for retrieval (pooling pool, separate GPUs, token-batched) and screenshot understanding (vision encoder + LM), all behind OpenAI-compatible endpoints so customer SDKs point at one base URL. Contract tests catch a tool-choice semantic difference before a client migration breaks.

Governance grows with variant count: adapters need owners, training-data provenance, eval results per adapter version and retirement policy, exactly like models. A registry with approval for customer-facing adapters prevents silent behaviour changes when an adapter is retrained. Capacity planning should model adapter working set per replica, not just request rate, since cache behaviour — not raw throughput — usually sets the tail latency in multi-LoRA fleets.

## Comparisons & trade-offs
| Approach | Variant cost | Latency | Isolation | Complexity |
|---|---|---|---|---|
| Full model per variant | Highest | Best | Strongest | Fleet explosion |
| Merged LoRA replica | Medium | Best | Strong | Replica per hot variant |
| Dynamic multi-LoRA | Lowest | Cache-miss risk | Needs care | Adapter cache/scheduling |
| Prompt-only customisation | Zero | Baseline | Weak | Quality ceiling |
| Separate pooling fleet | N/A | Tuned batching | Strong | Extra fleet to run |

## Failure modes & traps
- Adapter cache thrash when working set exceeds GPU cache; tail latency explodes.
- Tenant isolation bugs: wrong adapter served, or prefix cache shared across adapters.
- Image token explosion from unresized uploads destroying prefill budgets.
- Pooling bursts colocated with generation, stalling decode SLOs.
- Claiming OpenAI compatibility without contract tests; subtle field semantics break clients.
- Adapter versioning absent, so behaviour changes cannot be attributed or rolled back.

## Interview follow-ups
**Q: Multi-LoRA vs merged replicas?** A: Dynamic adapters minimise marginal variant cost with cache-miss risk; merge hot/stable variants for best latency. Hybrid is common.
**Q: Adapter cache sizing?** A: Working-set analysis by tenant traffic; tenant-aware routing to raise hit rate; CPU tier for warm adapters.
**Q: Multimodal serving bottlenecks?** A: Encoder throughput and image-token prefill; resize policy, embedding caching, encode disaggregation.
**Q: Pooling vs generation serving differences?** A: No decode loop; batch by tokens; throughput SLOs; isolate from latency-sensitive generation.
**Q: API compatibility discipline?** A: Contract tests, documented deviations, usage/error format fidelity, versioned behaviour.

## Deep dive — derivations, edge cases and decision rules

### Adapter arithmetic and cache pressure
For one adapted matrix, LoRA replaces a dense update $\Delta W$ with $BA$, where $A$ is $r\times k$ and $B$ is $d\times r$. Stored parameters fall from $dk$ to $r(d+k)$. With $d=k=4096$ and $r=16$, that is $131{,}072$ values instead of $16.8$ million, a $128\times$ reduction for that matrix. Across $32$ layers and four projections, fp16 storage is roughly $32\times4\times131{,}072\times2\approx33.5$ MB before scales and metadata. Rank therefore buys capacity linearly, while quality often saturates sublinearly; doubling $r$ from $16$ to $32$ doubles cache footprint and adapter-load bytes without doubling benefit.

$$
\text{bytes}_{adapter}\approx 2r\sum_{layers}(d+k),\qquad
P(\text{miss})\approx 1-\frac{\text{effective cache slots}}{\text{working set}}
$$

The second expression is deliberately crude: skewed tenant traffic makes a small cache effective, uniform traffic makes it nearly useless. Pooling has a different bottleneck. Embedding $N$ texts of length $L$ costs attention work growing near $NL^2$ for encoder models, so batching by padded length can waste more compute than batching by request count saves. Multimodal prefill similarly converts pixels into tokens; halving image width and height quarters visual tokens when patch size is fixed.

### A second example: legal-document variants
Hypothetical: a contracts platform maintains $900$ jurisdiction adapters, but the top $60$ receive $88\%$ of $40$ requests/s. Each rank-$16$ adapter is $34$ MB; a $4$ GB GPU adapter cache holds about $117$ adapters after fragmentation. Tenant-aware routing gives a $94\%$ hit rate and a miss loads $34$ MB over a $20$ GB/s interconnect in $1.7$ ms of raw transfer, yet allocator and synchronisation raise observed delay to $90$ ms. Expected added latency is $0.06\times90=5.4$ ms, acceptable against $700$ ms generation. Sensitivity: if traffic flattens so the top $60$ receive only $45\%$, hit rate falls to perhaps $58\%$; expected delay becomes $37.8$ ms and p95 becomes a miss almost by definition. The remedy is not a bigger cache alone but merging the stable top $20$, sharding by jurisdiction, or rejecting long-tail adapters to a slower pool. If rank rises to $64$, adapter size quadruples to $136$ MB, cache slots fall to about $29$, and the same traffic produces thrash despite better isolated quality.

The same fleet serves clause embeddings. Padding batches to the longest $2{,}048$-token clause when median length is $180$ wastes roughly an order of magnitude; length-bucketed batches recover most of it.

### Edge cases
Adapters trained for one base-model revision can load silently into another and degrade output without shape errors. Prefix-cache keys that omit adapter version leak style or tenant data across variants. Vision inputs with extreme aspect ratios explode token counts, while pooling requests with one huge document head-of-line block thousands of short embeddings. OpenAI-compatible surfaces often differ in streaming error frames, usage fields, or tool-choice handling, breaking clients that tested only happy paths.

### Decision rules
If an adapter exceeds $15\%$ of a replica's traffic for seven days, then merge it or pin it permanently. If cache hit rate falls below $85\%$ at p95-sensitive tiers, then shard by tenant or enlarge cache before adding replicas. If rank doubling improves task score by under $0.3$ points, then keep the smaller rank for cache density. If image tokens exceed $40\%$ of prefill, then enforce resize budgets and cache visual embeddings. If pooling p95 latency doubles during chat peaks, then separate pools rather than tuning batch sizes indefinitely.

Capacity planning should track adapter working set per replica alongside tokens/s, because a fleet can meet aggregate throughput while one hot tenant destroys tail latency. Record hit rate, load latency, and evictions by adapter tier, and alert when evictions per minute double week over week. Multimodal traffic needs its own accounting: images per request, visual tokens per image, and encoder queue time should appear beside prefill metrics, otherwise a screenshot feature silently consumes the chat budget. Pooling fleets should report tokens per batch and padding ratio; a padding ratio above $1.4$ usually means length bucketing or sorting is broken. Compatibility testing belongs in release gates, with recorded client requests replayed against each engine upgrade.

### Sources
- [LoRA: Low-Rank Adaptation of Large Language Models](https://arxiv.org/abs/2106.09685)
- [OpenAI Chat Completions API reference](https://platform.openai.com/docs/api-reference/chat)

## Cheat sheet
- Multi-LoRA: shared base + adapter cache; route by tenant; version adapters; isolate caches.
- Multimodal: encoder + image-token prefill dominate; cache embeddings, consider encode pools.
- Pooling: embeddings/rerankers batch by tokens; separate SLOs and preferably GPUs.
- OpenAI-compatible surface needs contract tests, not just endpoint names.
- Adapter identity belongs in routing and cache keys everywhere.

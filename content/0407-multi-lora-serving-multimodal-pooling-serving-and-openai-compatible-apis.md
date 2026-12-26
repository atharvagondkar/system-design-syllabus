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

## Cheat sheet
- Multi-LoRA: shared base + adapter cache; route by tenant; version adapters; isolate caches.
- Multimodal: encoder + image-token prefill dominate; cache embeddings, consider encode pools.
- Pooling: embeddings/rerankers batch by tokens; separate SLOs and preferably GPUs.
- OpenAI-compatible surface needs contract tests, not just endpoint names.
- Adapter identity belongs in routing and cache keys everywhere.

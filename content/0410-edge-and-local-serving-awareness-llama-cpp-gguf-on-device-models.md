---
title: Edge and local serving awareness: llama.cpp, GGUF, on-device models
group: 17 · Latest AI systems design
order: 410
---
# Edge and local serving awareness: llama.cpp, GGUF, on-device models

## Definition
Edge/local serving runs language models on user devices or nearby hardware — phones, laptops, browsers, on-prem appliances — instead of cloud GPUs. llama.cpp is the dominant open-source local inference engine (C/C++, CPU and GPU backends, quantised models); GGUF is its model file format packaging weights, tokeniser and metadata, typically with 2–8 bit quantisation. On-device models from platform vendors (Apple, Google, Microsoft) provide OS-integrated small models with system APIs.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| device model       |     | llama.cpp local    |     | on-device answer   |
| (GGUF)             | --> | runtime            | --> |                    |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- cloud fallback ----+
```

## Intuition
Local serving trades model capability for privacy, latency, offline availability and zero marginal cost. A 3–8B quantised model on a laptop will not match a frontier cloud model, but it answers instantly, works on a plane, never sends data anywhere, and costs nothing per token. The design skill is routing: what runs locally, what escalates to cloud, and how quality differences are managed.

## How it works / Formal theory
llama.cpp mechanics: GGUF files with quantisation schemes (Q4_K_M, Q5, Q8, IQ variants) balancing size/quality; memory-mapped weights, CPU inference with SIMD kernels, GPU offload of layers (Metal/CUDA/Vulkan), KV cache quantisation, grammar-constrained sampling, speculative decoding support, and an OpenAI-compatible local server. Performance is bandwidth-bound: tokens/sec ≈ memory bandwidth / bytes read per token, so quantisation and model size directly set speed on a given device.

Device constraints: RAM (model + KV must fit alongside the OS/apps), thermal throttling under sustained generation, battery, storage for model downloads, and huge hardware heterogeneity. Mobile NPUs/GPUs via platform frameworks (Core ML/MLX on Apple, NNAPI/MediaPipe/LiteRT on Android, DirectML/ONNX Runtime on Windows) accelerate small models; WebGPU enables in-browser inference with download-size caveats.

Hybrid architecture patterns: local-first with cloud escalation on low confidence/complexity; local preprocessing (redaction, classification, embeddings) before cloud calls; local embeddings for private retrieval; cloud model with local fallback offline. Sync and versioning: model updates as app assets with staged rollout, capability detection per device tier, graceful degradation to smaller models.

Quality expectations: small quantised models handle summarisation, classification, extraction, rewriting and simple chat well; multi-step reasoning, broad knowledge and long-context fidelity degrade. Evals must run on-device-class models, not cloud proxies, and quantisation level is a quality variable (Q4 vs Q8 differences are measurable on hard slices).

```
tokens/sec ≈ memory_bandwidth / model_bytes_read_per_token
8B model Q4 ≈ 4.5GB; laptop bandwidth 100GB/s -> theoretical ~22 tok/s decode
phone bandwidth ~50GB/s with 3B Q4 (~1.8GB) -> ~25 tok/s before overheads/thermals
```

## Worked example
Hypothetical: a notes app adds AI features with privacy as the selling point. Tiering: on-device 3B Q4 model handles summarisation, title generation and tag extraction offline; embeddings run locally for private semantic search; complex multi-note synthesis escalates to a cloud model only with explicit user action and a data-sharing notice. Device capability detection selects 3B vs 1.5B vs cloud-only by RAM/chip tier. Model ships as a 1.9GB optional download with staged rollout and checksum verification. Eval suite runs against the actual GGUF artefacts on representative devices; Q4 vs Q5 comparison shows summarisation parity but extraction errors up 1.6 points at Q4, so extraction uses grammar-constrained decoding to recover reliability. Thermal guardrails cap generation length on phones and pause background indexing when hot.

Distribution and support realities: model files are large assets needing delta updates, integrity checks and rollback; crash and quality telemetry from devices must respect the same privacy promise that justified local serving, using aggregated, opt-in reporting. Support teams need device-tier diagnostics, since a slow-AI complaint may mean thermal throttling, a low-RAM tier model, or an outdated artefact — each with a different remedy.

## Comparisons & trade-offs
| Option | Privacy | Capability | Latency | Marginal cost | Constraints |
|---|---|---|---|---|---|
| Cloud frontier | Data leaves device | Highest | Network-bound | Per token | Connectivity, compliance |
| Laptop local (llama.cpp) | Full | Medium (7–32B quantised) | Fast, local | Zero | RAM, thermals |
| Phone on-device | Full | Small models | Instant | Zero | Battery, memory, download size |
| Browser WebGPU | Full | Small–medium | Local after download | Zero | Download, browser support |
| On-prem appliance | Within org | Medium–large | LAN | Capex | Ops burden |

## Failure modes & traps
- Assuming desktop-class performance on phones; thermals throttle sustained generation quickly.
- Model download size ignored in onboarding; users on metered connections abandon.
- Evaluating cloud model quality and shipping a small quantised model with different failure modes.
- No capability tiering: one model size crashes low-RAM devices.
- Privacy claims undermined by telemetry or silent cloud fallback.
- Grammar/structured output unsupported in the chosen local runtime, breaking extraction features.

## Interview follow-ups
**Q: What runs locally vs cloud?** A: Privacy-sensitive, latency-critical, offline and simple tasks locally; complex reasoning/long-context escalates with consent and clear UX.
**Q: GGUF quantisation choice?** A: Q4_K_M-class for size/speed balance, higher precision where evals show slice degradation; validate on target devices.
**Q: Speed estimation on device?** A: Memory bandwidth divided by bytes/token, derated for overheads and thermals.
**Q: Hybrid routing signals?** A: Task type, confidence, context length, connectivity, user privacy settings.
**Q: Update/versioning strategy?** A: Model as versioned asset, staged rollout, capability detection, rollback, eval per artefact.

## Deep dive — derivations, edge cases and decision rules

### Bandwidth, KV growth, and thermal derating
Decode reads most weights for each generated token in small-batch local inference, so speed approximates memory bandwidth divided by bytes per token. Quantisation reduces both storage and read traffic, but KV cache grows with context and can rival weights. For a transformer, KV bytes are approximately $2\times layers\times kv\_heads\times head\_dim\times context\times bytes\_per\_value$. A hypothetical $32$-layer model with $8$ KV heads, head dimension $128$, fp16 values, and $8{,}192$ context needs $2\times32\times8\times128\times8192\times2\approx1.07$ GB. At $32{,}768$ context that becomes $4.3$ GB, potentially exceeding a $4$-bit $7$B model's weights.

$$
\text{tok/s}\approx\frac{BW_{effective}}{W_{bytes}+KV_{read}},\qquad
KV\approx2LH_{kv}D\,C\,b
$$

Effective bandwidth is the derated figure after thermals, competing apps, and memory contention. A device advertising $100$ GB/s may sustain $65$ GB/s after ten minutes; planning on the advertised number overstates speed by $54\%$ relative to sustained reality.

### A second example: field-inspection tablet
Hypothetical: inspectors dictate notes offline and need structured defect extraction on rugged tablets with $8$ GB RAM. A $4$B model at roughly $4.5$ bits per weight occupies about $2.3$ GB; runtime, tokeniser, and a $4{,}096$-token KV cache add $0.8$ GB, leaving headroom for the inspection app and camera. At sustained bandwidth $38$ GB/s, ideal decode is $38/2.3\approx16.5$ tokens/s; measured overhead gives $12$ tokens/s. A $350$-token extraction therefore takes $29$ seconds, too slow interactively but acceptable as background processing while the inspector photographs the next asset. Sensitivity: moving to an $8$B Q4 model doubles weight bytes to about $4.6$ GB, halves ideal speed to $8$ tokens/s, and pushes total memory near the limit once photos are buffered; quality gains must exceed the workflow cost. Reducing context from $4{,}096$ to $2{,}048$ saves only a few hundred MB here, while shortening output from $350$ to $160$ tokens cuts latency by $54\%$ with no model change. If ambient heat derates bandwidth by $35\%$, extraction stretches to about $45$ seconds and queueing across inspections becomes the real constraint.

Grammar-constrained extraction is valuable precisely because the small model is weakest at format discipline; the runtime feature can matter more than one quantisation step.

### Failure corners
Memory-mapped GGUF files compete with page cache and can stutter when storage is slow or nearly full. GPU offload that splits layers across CPU and GPU may be slower than CPU-only if synchronisation dominates. Model downloads interrupted on metered links need resumable, checksummed delivery. Accessibility features, background sync, and OS updates can reclaim memory mid-generation. Silent cloud fallback breaks the privacy promise that justified local deployment.

### Decision rules
If sustained tokens/s on the lowest supported device is under $8$, then restrict local use to background or short-output tasks. If model plus KV plus app exceeds $65\%$ of RAM, then ship a smaller tier rather than relying on swap. If context beyond $8{,}192$ tokens is required on phones, then quantise KV or summarise locally before generation. If download size exceeds $500$ MB, then make it optional, resumable, and Wi-Fi-aware. If quality difference between Q4 and Q8 is under one point on target slices, then choose Q4 and spend remaining budget on grammar constraints and evals.

Supportability deserves design attention equal to inference speed. Expose device tier, model version, quantisation, context limit, and thermal state in diagnostics that users can share voluntarily, so slow or wrong answers can be attributed without collecting content. Model assets need staged rollout with automatic halt when crash rate, out-of-memory kills, or extraction quality regress on a device slice. Battery accounting should be visible to product teams: background indexing that saves cloud cost but drains $8\%$ battery daily will be disabled by users. Accessibility and language slices need on-device evals too, because small models often degrade unevenly across languages and dialects.

### Sources
- [llama.cpp project](https://github.com/ggml-org/llama.cpp)
- [GGUF format specification](https://github.com/ggml-org/ggml/blob/master/docs/gguf.md)

## Cheat sheet
- llama.cpp + GGUF: quantised local inference, CPU/GPU offload, grammar support, local server.
- Decode speed ≈ memory bandwidth / bytes per token; quantisation sets both size and speed.
- Tier by device capability; design hybrid local/cloud routing with consent.
- Eval the actual on-device artefact; watch thermals, battery, download size.
- Privacy is the feature: no silent cloud fallback or leaky telemetry.

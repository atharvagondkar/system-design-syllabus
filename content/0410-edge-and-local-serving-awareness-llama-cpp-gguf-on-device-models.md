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

## Cheat sheet
- llama.cpp + GGUF: quantised local inference, CPU/GPU offload, grammar support, local server.
- Decode speed ≈ memory bandwidth / bytes per token; quantisation sets both size and speed.
- Tier by device capability; design hybrid local/cloud routing with consent.
- Eval the actual on-device artefact; watch thermals, battery, download size.
- Privacy is the feature: no silent cloud fallback or leaky telemetry.

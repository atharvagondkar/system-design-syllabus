---
title: Quantisation and model compression serving trade-offs
group: 15 · AI/ML system design
order: 292
---
# Quantisation and model compression serving trade-offs

> 15.1 LLM inference serving · Priority P1

## Definition

Quantisation represents model weights (and optionally activations and KV cache) in lower-precision formats — FP16/BF16 to FP8, INT8, INT4 — shrinking memory footprint and bandwidth demand, which are the binding constraints in LLM serving. Related compression includes pruning (removing weights/structures), distillation (training a smaller model), and low-rank factorisation. Serving trade-off: smaller/faster/cheaper versus quality degradation that is task-dependent and must be measured, not assumed.

## Intuition

Decode speed is bounded by reading weights from HBM every step; halving weight bytes roughly doubles the step-rate ceiling and halves memory, freeing room for KV cache and larger batches. Models are surprisingly robust to precision loss because weights are over-parameterised — but robustness has cliffs, and they appear first in reasoning, rare tokens, and long contexts. Quantisation is buying hardware efficiency with a quality currency you must audit.

## Diagram

```
FP16 70B = 140 GB   FP8/INT8 = 70 GB   INT4 = 35 GB (+scales)
[Quantised weights] --> [Faster decode: fewer bytes from HBM]
        gate on task evals, not perplexity alone
```

## How it works / Formal theory

Schemes differ in what is quantised. **Weight-only** (GPTQ, AWQ: INT4/INT8 weights, FP16 activations) targets decode bandwidth and memory; dequantisation happens on the fly in kernels. **Weight+activation** (SmoothQuant, FP8 dynamic) also accelerates prefill compute on tensor cores with native FP8/INT8 support. Granularity matters: per-tensor scales are crude, per-channel better, group-wise (128-weight groups) standard for INT4. Calibration data determines scales/clipping; outliers in activations are the core difficulty, handled by smoothing, clipping, or keeping sensitive layers in higher precision.

```
memory: 70B params FP16=140 GB, FP8/INT8=70 GB, INT4=35 GB (+scales)
decode step floor = weight_bytes / HBM_BW: 140GB/3TB/s=47ms -> INT4 ~12ms
  (real gains less: KV reads, kernel overhead, dequantisation)
quality check: perplexity delta + task evals (reasoning, code, long-context)
```

FP8 (E4M3) has become the sweet spot on H100-class hardware: near-lossless for most models, native tensor-core support, halves memory. INT4 weight-only roughly doubles again with small but measurable degradation, often acceptable for chat, riskier for exacting tasks. KV-cache quantisation is a separate lever with its own quality profile. Structured pruning and distillation change the model itself — bigger wins possible, retraining cost incurred, quality revalidation mandatory.

## Worked example

Hypothetical: serving a 70B chat model, target TPOT ≤ 30 ms, H100 80 GB GPUs. FP16 weights (140 GB) need tensor parallel across ≥2 GPUs, step floor ~47 ms/2 ≈ 24 ms plus interconnect — feasible but 2 GPUs per replica. FP8 (70 GB) fits one GPU with ~8 GB KV room; step floor ~23 ms; quality eval hypothetical: perplexity +0.4%, task scores within noise. INT4 (35 GB) fits one GPU with 40+ GB for KV — much larger batches/contexts — step floor ~12 ms; hypothetical eval: chat quality fine, multi-step maths accuracy −2.5 points. Decision: FP8 for premium reasoning tier, INT4 for high-volume general chat, routing by task. Cost consequence: INT4 replica serves roughly 2x tokens/s of FP8 at same TPOT, halving cost per token for that tier — the business case quantified, quality gate explicit.

## Comparisons & trade-offs

| Format | Bytes/param | Speed/memory gain | Quality risk | Hardware |
| --- | --- | --- | --- | --- |
| BF16/FP16 | 2 | Baseline | None | Universal |
| FP8 | 1 | ~2x | Very low | H100+, native kernels |
| INT8 weight-only | 1 | ~2x decode | Low | Broad support |
| INT4 group-wise (AWQ/GPTQ) | 0.5 | ~3–4x decode | Moderate, task-dependent | Kernel-dependent |
| INT4 activations too | 0.5 | Prefill gains too | Higher | Newer kernels/hardware |

## Failure modes & traps

- **Eval-free deployment**: perplexity looks fine while reasoning/code/long-context quietly degrade; eval the actual task mix per format.
- **Calibration mismatch**: quantising with generic calibration data for a specialised domain model clips the wrong outliers.
- **Kernel reality**: theoretical bandwidth gains unrealised if dequantisation kernels are immature for your shapes/hardware; benchmark end-to-end TPOT and throughput.
- **Activation outliers** wrecking naive INT8; use smoothing/per-token scales or stay weight-only.
- **KV quantisation interactions** with long context compounding weight-quantisation error.
- Forgetting scale/zero-point overhead and embedding/LM-head layers often kept in higher precision in memory maths.

## Interview follow-ups

**Q: Why does quantisation help decode more than prefill (weight-only)?** A: Decode is bandwidth-bound reading weights; prefill is compute-bound and activations remain FP16, so weight-only schemes barely move prefill.
**Q: FP8 vs INT4 decision process?** A: Hardware support, quality evals on real tasks, memory headroom needed for KV/batch, cost-per-token target; FP8 default, INT4 where evals pass and volume justifies.
**Q: How do you validate quality?** A: Held-out task suites (reasoning, code, extraction, long-context), perplexity as smoke test, shadow traffic comparison, gradual rollout with quality monitors.
**Q: Quantisation vs smaller distilled model?** A: Distillation can beat quantised-big-model quality at same size but costs training and loses generality; quantisation is immediate and reversible.
**Q: What breaks first at INT4?** A: Multi-step reasoning, rare-token handling, precise copying/arithmetic — exactly the capabilities premium tiers sell.

## Operational notes

Rollout discipline mirrors model releases: quantised variants pass the same eval gates, shadow traffic compares outputs on real prompts, and canary percentages watch quality proxies and latency together. Keep the higher-precision variant deployable for instant rollback and for traffic classes where evals are marginal. Document which layers were kept in higher precision and why, because that detail determines both the real memory saving and the failure modes support teams will see.

## Cheat sheet

- Weight bytes drive decode: 70B = 140/70/35 GB at FP16/FP8/INT4.
- FP8 near-lossless sweet spot on modern GPUs; INT4 weight-only for volume tiers.
- Group-wise scales, calibration data, outlier handling decide quality.
- Freed memory becomes KV cache and batch size — count it in capacity maths.
- Eval real tasks per format; perplexity alone is insufficient.
- Benchmark kernels end-to-end; theoretical gains need kernel support.

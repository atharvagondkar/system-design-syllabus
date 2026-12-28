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

## Deep dive — derivations, edge cases and decision rules

Quantisation error analysis starts with the quantiser itself. For a group of weights mapped to $k$-bit integers with scale $s$, each weight carries rounding error roughly uniform on $[-s/2, s/2]$, variance $s^{2}/12$. Because $s$ is set by the group's range, a single outlier weight inflates $s$ and coarsens every other weight in the group — the mathematical reason group-wise scales and outlier-aware methods such as AWQ's activation-aware scaling or GPTQ's Hessian-based error compensation beat naive round-to-nearest. Error then propagates through layers: output perturbation grows with the product of layer gains, so early layers and sensitive projections (often down-projections and the LM head) deserve higher precision. The serving-side derivation is Amdahl's law applied to step time. If weight streaming is fraction $f$ of decode step time and quantisation speeds that fraction by factor $g$, overall speedup is:

$$S = \frac{1}{(1-f) + f/g}, \qquad T_{\mathrm{step}} = T_{\mathrm{weights}} + T_{\mathrm{KV}} + T_{\mathrm{overhead}}$$

With $f = 0.8$ and $g = 4$ (FP16 to INT4 weight bytes), $S = 1/(0.2+0.2) = 2.5$, not 4. As context lengthens, $T_{\mathrm{KV}}$ grows and $f$ shrinks, so the same INT4 model shows spectacular speedups on short chat and modest ones on 64k-context workloads. Prefill behaves differently again: weight-only quantisation leaves activation compute in FP16, so prefill gains come mainly from reduced weight traffic amortised over many prompt tokens — small. FP8 weight-plus-activation quantisation is the scheme that moves prefill, because tensor cores execute the matrix multiplies themselves at higher throughput.

Second quantified example (hypothetical): a 32B model served for code completion, short contexts, batch 16. FP16 weights are 64 GB, fitting one 80 GB GPU with little KV room; step time measured hypothetically at 38 ms, of which weight streaming is about 30 ms. INT4 group-wise weights are about 16 GB plus scales, freeing roughly 48 GB for KV and larger batches; weight streaming falls to about 8 ms, but dequantisation and KV reads keep step time near 16 ms, a 2.4x gain rather than 4x. Sensitivity check: if context length doubles so KV reads grow from 5 ms to 10 ms of the step, INT4 step time rises to about 21 ms and the gain over FP16 shrinks toward 1.9x, while the memory saving still permits the larger batch that partially compensates in throughput. If batch instead doubles at short context, weight streaming amortises across more sequences, $f$ falls, and quantisation's latency edge narrows further even as its capacity edge (fitting the batch at all) becomes decisive. Hypothetical quality: exact-match completion acceptance drops 1 point at INT4 but 4 points on rare-API suggestions, showing where the error concentrates.

Edge cases beyond the usual list: calibration sets drawn from generic web text misrepresent code, maths, or low-resource languages, so scales are tuned for the wrong activation distribution and quality cliffs appear only for those users. Mixture-of-experts models quantise unevenly because rarely-routed experts see little calibration data and can degrade silently until a query routes to them. Quantised checkpoints also interact with speculative decoding: a draft distilled from the FP16 target may accept worse against an INT4 target whose distribution shifted. Numerical issues in dequantisation kernels can produce rare NaNs or overflow on specific shapes, visible only at particular batch and sequence lengths. Finally, embeddings and tied LM heads kept in FP16 can dominate memory for smaller models, so headline bytes-per-parameter overstates savings exactly where models are small.

Decision rules: if the workload is decode-heavy, short-context, and memory-capped, then INT4 weight-only is the right lever because weight streaming dominates step time. If prefill dominates cost, then choose FP8 weight-plus-activation over INT4 weight-only, because only the former accelerates the matrix multiplies. If evals show reasoning or rare-token degradation beyond budget at INT4, then serve FP8 for that tier and route volume traffic to INT4, because quality loss is task-concentrated, not uniform. If the model is MoE or domain-specialised, then calibrate on representative traffic and validate per-expert or per-domain, because generic calibration hides the failure. If kernel benchmarks on your shapes show less than half the theoretical gain, then fix kernels or format before rollout, because bandwidth arithmetic is a ceiling, not a promise.

### Sources

- [GPTQ: Accurate Post-Training Quantization for Generative Pre-trained Transformers](https://arxiv.org/abs/2210.17323)
- [AWQ: Activation-aware Weight Quantization for LLM Compression and Acceleration](https://arxiv.org/abs/2306.00978)

## Cheat sheet

- Weight bytes drive decode: 70B = 140/70/35 GB at FP16/FP8/INT4.
- FP8 near-lossless sweet spot on modern GPUs; INT4 weight-only for volume tiers.
- Group-wise scales, calibration data, outlier handling decide quality.
- Freed memory becomes KV cache and batch size — count it in capacity maths.
- Eval real tasks per format; perplexity alone is insufficient.
- Benchmark kernels end-to-end; theoretical gains need kernel support.

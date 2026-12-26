---
title: Quantisation latest: FP8, NVFP4/MXFP4, AWQ/GPTQ and KV-cache quantisation
group: 17 · Latest AI systems design
order: 404
---
# Quantisation latest: FP8, NVFP4/MXFP4, AWQ/GPTQ and KV-cache quantisation

## Definition
Quantisation reduces the numeric precision of model weights, activations and/or KV cache — from BF16/FP16 down to FP8, INT8, INT4 or 4-bit floating-point formats such as NVFP4 and MXFP4 — to cut memory footprint, increase throughput and fit larger models or batches on given GPUs. Weight-only methods (AWQ, GPTQ) quantise weights to 4 bits while activations stay higher precision; FP8 quantises weights and activations for tensor-core acceleration; KV-cache quantisation stores attention state in FP8/INT8 to expand context capacity.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| weights/KV         |     | quantised kernels  |     | inference          |
| (FP8/NVFP4)        | --> |                    | --> |                    |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- quality regression check ----+
```

## Intuition
Weights dominate memory and decode bandwidth: halving bytes per weight roughly doubles decode speed headroom and halves the GPUs needed to hold the model — if quality survives. The art is in where precision matters: a few outlier channels/activations carry disproportionate importance, and naive rounding destroys them. Modern methods are mostly about protecting the sensitive parts while crushing the rest.

## How it works / Formal theory
Formats: FP8 (E4M3 for weights/activations, E5M2 wider range) has hardware tensor-core support on recent GPUs and needs scaling factors per tensor/block to map ranges. MXFP4/NVFP4 are microscaling 4-bit float formats with small block-shared scales (e.g. 16/32-element blocks), designed for Blackwell-class hardware, giving 4-bit storage with float-like dynamic range. INT8/INT4 are integer formats needing scales/zero-points.

Methods: GPTQ quantises weights layer-by-layer using Hessian information from calibration data to compensate rounding errors. AWQ protects salient weight channels identified by activation magnitudes, scaling them up before quantisation. SmoothQuant migrates activation outliers into weights to enable INT8/FP8 activation quantisation. Calibration data representativeness matters: quantising with English chat calibration then serving code or another language can degrade unevenly.

KV-cache quantisation (FP8/INT8 per-token or per-channel scales) halves/quarters KV memory, enabling longer contexts, larger batches and bigger prefix caches; quality impact is usually small but grows with context length and reasoning sensitivity. Combined stacks (FP8 weights+activations+KV) compound errors — validate the combination, not each piece alone.

```
memory_weights = params * bytes_per_param
70B model: BF16 140GB -> FP8 70GB -> INT4 ~35GB (+ scales overhead)
decode is bandwidth-bound: fewer bytes/weight -> faster TPOT, larger batches
quality validation: perplexity is necessary, task evals are decisive
```

Quality assessment: benchmark deltas on your eval suite (not just perplexity), slice checks (code, maths, multilingual, long-context retrieval), and generation sanity at temperature. Some capabilities degrade first: precise arithmetic, rare-token handling, long-context recall. Serving support matters as much as format: kernel maturity (Marlin for INT4, native FP8 paths) determines realised speedup; a format without fast kernels is a storage saving only.

## Worked example
Hypothetical: a 70B model served BF16 across 2x80GB GPUs per replica, TPOT 38ms. FP8 weight+activation quantisation with per-block scales: fits one GPU with room for KV, TPOT 21ms, eval suite delta -0.3 points (within noise), fleet cost per token down ~45%. INT4 AWQ: TPOT 15ms and smaller footprint, but maths slice drops 2.1 points and code completion acceptance falls; rejected for the main route, adopted for a high-volume classification route where evals are flat. FP8 KV cache enabled on top of FP8 weights: max context/batch capacity up ~70%, long-context retrieval eval -0.4 points at 100k, accepted with monitoring. NVFP4 evaluated on newer hardware in staging: promising throughput, but kernel/serving maturity and eval deltas keep it out of production until the next hardware refresh.

## Comparisons & trade-offs
| Scheme | Bytes/param | Speedup source | Quality risk | Hardware/kernel need |
|---|---|---|---|---|
| FP8 W+A | 1 | Tensor cores + bandwidth | Low–medium | FP8-capable GPU |
| INT8 (SmoothQuant) | 1 | Tensor cores | Low–medium | Broad support |
| AWQ/GPTQ INT4 weight-only | ~0.5 | Bandwidth, footprint | Medium, slice-dependent | Marlin-class kernels |
| NVFP4/MXFP4 | ~0.5 | 4-bit tensor cores | Medium, maturing | Blackwell-class |
| KV FP8/INT8 | KV only | Capacity, batch, context | Low, grows with context | Engine support |

## Failure modes & traps
- Validating with perplexity only; task slices (maths/code/long-context) degrade first.
- Calibration data unrepresentative of production distribution.
- Stacking quantisations (weights+activations+KV) without combined validation.
- Assuming theoretical bytes saved equals speedup; kernel maturity decides.
- Quantising small models aggressively where capacity was never the constraint.
- Forgetting scales/zero-point overhead and dequantisation cost in memory maths.

## Interview follow-ups
**Q: FP8 vs INT4 weight-only?** A: FP8 accelerates compute and bandwidth with lower quality risk on supporting hardware; INT4 minimises footprint/bandwidth but risks slice degradation and needs good kernels.
**Q: AWQ vs GPTQ idea?** A: AWQ protects salient channels via activation-aware scaling; GPTQ compensates rounding using Hessian-based error feedback. Both need calibration data.
**Q: KV-cache quantisation trade-off?** A: More context/batch/cache capacity for small quality risk that grows with context length; validate long-context evals.
**Q: How do you validate a quantised deployment?** A: Full eval suite with slice breakdowns vs BF16 baseline, long-context and reasoning checks, canary with quality monitoring.
**Q: NVFP4/MXFP4 significance?** A: Microscaling 4-bit floats with block scales aim for INT4 footprint with float range and native tensor-core speed on new hardware; maturity is the gating factor.

## Cheat sheet
- Quantisation trades precision for memory, bandwidth and tensor-core speed.
- FP8: balanced default on modern GPUs. INT4 AWQ/GPTQ: max compression, slice risk.
- NVFP4/MXFP4: 4-bit microscaling floats, new hardware, maturing kernels.
- KV quantisation buys context/batch capacity; validate at long context.
- Validate combined stack on task evals by slice, never perplexity alone.

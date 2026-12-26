---
title: Speculative decoding latest: EAGLE, MTP, n-gram and draft models
group: 17 · Latest AI systems design
order: 403
---
# Speculative decoding latest: EAGLE, MTP, n-gram and draft models

## Definition
Speculative decoding accelerates autoregressive generation by proposing multiple candidate tokens cheaply, then verifying them in one parallel forward pass of the target model. Accepted tokens are kept; the first rejected position is resampled from the target distribution, preserving the target model's output distribution exactly (in the classic algorithm). Proposal methods include small draft models, EAGLE-style feature-level draft heads, multi-token prediction (MTP) heads trained into the model, Medusa-style parallel heads, and n-gram/prompt-lookup methods that propose tokens copied from context.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| draft model        |     | target model       |     | accepted tokens    |
|                    | --> | verify             | --> |                    |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- speedup vs cost ----+
```

## Intuition
Decode is memory-bandwidth-bound: generating one token requires reading all model weights, yet the arithmetic units sit mostly idle. Verifying k proposed tokens costs barely more than generating one, because the same weight reads serve k positions. Speculation converts idle compute into fewer sequential steps — when proposals are good. When acceptance is low, it wastes compute and can slow things down.

## How it works / Formal theory
Algorithm: draft proposes tokens x1..xk with distributions q; target computes p at each position in parallel; accept xi with probability min(1, p(xi)/q(xi)); on first rejection, sample from the normalised residual distribution; if all accept, sample a bonus token. Expected tokens per step grows with acceptance rate α:

```
E[tokens/step] ≈ (1 - α^(k+1)) / (1 - α)
α=0.8, k=5 -> ~3.7 tokens/step; α=0.5, k=5 -> ~1.97
speedup ≈ E[tokens/step] / (1 + draft_cost_ratio + verification_overhead)
```

Proposal methods: (1) Draft model — a small model from the same family; needs vocabulary alignment and its own KV, acceptance depends on draft quality. (2) EAGLE/EAGLE-2/3 — a lightweight autoregressive head conditioned on target hidden features, drafting token trees; high acceptance, small overhead, needs training per target model. (3) MTP — models trained with multi-token prediction heads (e.g. DeepSeek-style) reuse those heads for speculation; near-free drafting when available. (4) Medusa — parallel heads predicting future positions independently; simpler, lower acceptance. (5) N-gram/prompt lookup — propose continuations matching earlier context; zero model cost, excellent for templated, code-editing, RAG-quoting workloads, useless for novel text. Tree speculation verifies multiple candidate branches at once, trading compute for acceptance.

Serving interactions: speculation increases per-step tokens (scheduler budget), complicates batching (variable accepted lengths), interacts with structured-output constraints and logprob requirements, and helps most at low/moderate batch sizes — at high batch, decode becomes compute-bound and verification overhead erases gains. Acceptance rate by workload segment is the governing metric; adapt k dynamically or disable per-route where α is low.

## Worked example
Hypothetical: a coding assistant on a 70B-class model, batch sizes modest (interactive). Baseline TPOT 42ms. Draft-model speculation (1B draft, k=5): acceptance 0.72, effective TPOT 19ms, throughput per GPU +85% at same concurrency. EAGLE head: acceptance 0.81, TPOT 16ms, but requires training/validating a head per model version. N-gram lookup on code-edit requests (output largely copies input file): acceptance-equivalent very high, TPOT 11ms on that route, zero extra model memory. On open-ended chat traffic the same n-gram method accepts poorly and is disabled by route. At peak batch (64+ concurrent), gains shrink to ~15% and the scheduler reduces k adaptively. Quality checks confirm output distribution preservation; the only user-visible change is speed, plus slightly different sampling paths at temperature > 0.

## Comparisons & trade-offs
| Method | Acceptance | Overhead | Setup cost | Best for |
|---|---|---|---|---|
| Draft model | Medium–high | Draft KV + compute | Need aligned small model | General serving |
| EAGLE heads | High | Small head | Train per target model | Latency-critical, stable model |
| MTP heads | High | Minimal | Model must ship MTP | Models trained with MTP |
| Medusa heads | Medium | Small | Train heads | Simpler speculation |
| N-gram lookup | Workload-dependent | ~Zero | None | Code edit, templated, quoting |

## Failure modes & traps
- Enabling speculation at high batch where decode is compute-bound; throughput regresses.
- Fixed large k with low acceptance, wasting verification compute.
- Draft/target vocabulary or tokeniser mismatch silently destroying acceptance.
- Structured outputs/constrained decoding interacting badly with speculative verification.
- Measuring speedup on one workload and enabling globally; acceptance is segment-specific.
- Assuming output identical token-for-token at temperature > 0; distribution is preserved, samples differ.

## Interview follow-ups
**Q: Why is speculative decoding lossless?** A: Rejection sampling against target distributions guarantees samples from the target distribution, assuming correct implementation.
**Q: What determines speedup?** A: Acceptance rate, k, draft cost, and batch regime; E[tokens/step] formula with α.
**Q: EAGLE vs draft model?** A: EAGLE conditions on target features for higher acceptance and lower overhead, but needs per-model training; draft models are plug-and-play if a suitable small model exists.
**Q: When does speculation hurt?** A: Low acceptance workloads and high-batch compute-bound regimes; adapt k or disable per route.
**Q: N-gram speculation sweet spot?** A: Outputs that copy input — code edits, document revision, templated generation — with zero draft cost.

## Cheat sheet
- Propose k tokens cheaply, verify in parallel, rejection-sample to preserve target distribution.
- Speedup governed by acceptance α, k, draft overhead, batch size.
- EAGLE/MTP: high acceptance, per-model heads; draft model: flexible; n-gram: free for copy-heavy work.
- Helps most at low/moderate batch; adapt k, route by segment.
- Measure acceptance and TPOT per workload segment before enabling.

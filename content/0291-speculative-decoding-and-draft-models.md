---
title: Speculative decoding and draft models
group: 15 · AI/ML system design
order: 291
---
# Speculative decoding and draft models

> 15.1 LLM inference serving · Priority P2

## Definition

Speculative decoding accelerates LLM generation by using a small, fast draft model to propose several tokens, then verifying them in one parallel forward pass of the large target model. Accepted tokens are kept; the first rejected position is resampled from the target distribution, guaranteeing output distribution identical to target-only decoding (with correct rejection sampling). Variants include Medusa (extra prediction heads), EAGLE (feature-level drafting), and self-speculative schemes using early layers or n-gram caches.

## Intuition

Decode wastes the GPU: one token per weight-read. Verification of k drafted tokens costs barely more than one decode step because the target processes k positions in parallel, prefill-style. If the draft is usually right, you get several tokens per expensive step. The intuition is branch prediction for language: guess ahead cheaply, verify in bulk, never change the semantics.

## Diagram

```
[Draft model: guess gamma tokens] --> [Target model: verify in parallel]
        accept prefix, resample at first rejection (lossless)
```

## How it works / Formal theory

Each round: draft model autoregressively proposes γ tokens (γ typically 3–8); target scores all γ positions in one pass; tokens accepted while draft and target agree under rejection sampling: accept token x with probability min(1, p_target(x)/p_draft(x)); on rejection, sample from the normalised residual distribution. Expected tokens per round depends on per-token acceptance rate α:

```
E[tokens/round] = (1 - alpha^(gamma+1)) / (1 - alpha)
alpha=0.8, gamma=5 -> (1-0.8^6)/0.2 ~= 3.7 tokens per target pass
speedup ~= E[tokens] / (1 + gamma x draft_cost/target_cost)
draft cost ratio 0.05, gamma=5 -> denom 1.25 -> ~3x ideal, 1.5-2.5x real
```

Acceptance is workload-dependent: code, structured text, and predictable prose accept well; open-ended creative text and high-temperature sampling accept poorly. Batch size interacts negatively: at large batch, target decode is already compute-saturating, so verification's extra positions cost real time and speculation gains shrink or reverse — speculative decoding is primarily a latency technique for low-to-moderate batch, not a throughput technique at saturation. Draft model must share the target's tokenizer/vocabulary (or use head-based variants); training/aligning a good draft (distillation on target outputs) is part of the system cost. Tree speculation proposes branching candidates verified with tree attention, trading compute for higher acceptance.

## Worked example

Hypothetical: coding assistant, 70B target, TPOT 40 ms at batch 8, draft 1B model at 4 ms/token, γ=5, measured α=0.85 on code completions. E[tokens/round] = (1−0.85^6)/0.15 ≈ 4.15. Round time ≈ draft 5×4 ms + verify ~45 ms (slightly above single step) = 65 ms for 4.15 tokens → effective TPOT ≈ 15.7 ms, a 2.5x latency improvement. Same setup on brainstorming chat at temperature 1.0, α=0.55: E[tokens] = (1−0.55^6)/0.45 ≈ 2.16; round 65 ms → TPOT 30 ms, only 1.3x — maybe not worth complexity. At batch 128 throughput mode, verify cost grows with γ×batch positions and gains vanish; scheduler disables speculation when batch exceeds a threshold. Numbers are illustrative; the method — measure α per workload, compute expected tokens, compare round cost — is the deliverable.

## Comparisons & trade-offs

| Variant | Draft source | Acceptance | Overhead | Notes |
| --- | --- | --- | --- | --- |
| Draft model | Small separate model | High if aligned | Draft GPU/memory | Classic, flexible |
| Medusa heads | Extra heads on target | Medium | Minimal memory | Retraining heads |
| EAGLE | Feature-level autoregression | High | Small module | Strong current results |
| N-gram / prompt lookup | Context matching | Workload-dependent | Near zero | Great for RAG/editing |
| Self-speculative | Early exit layers | Medium | Scheduling complexity | No second model |

## Failure modes & traps

- **Distribution drift from sloppy acceptance**: greedy-match shortcuts change output distribution vs target; correct rejection sampling preserves it — know which your implementation does.
- **Acceptance collapse** on domain shift (new language, format); monitor α per route and fall back gracefully.
- **Throughput regression at large batch**: speculation tuned for latency quietly taxes saturated fleets; gate by batch size.
- **Draft/target tokenizer mismatch** making verification ill-defined.
- **KV cache management** for rejected tokens: rollback of cache state must be exact, a rich source of subtle bugs.
- Memory cost of draft model plus its KV shrinking target batch capacity.

## Interview follow-ups

**Q: Does speculative decoding change output quality?** A: With rejection sampling, no — distribution is provably the target's. Greedy variants preserve greedy output. Quality changes only from implementation shortcuts.
**Q: Choose γ how?** A: Optimise expected tokens per round cost given measured α and draft/target cost ratio; adaptive γ based on recent acceptance.
**Q: When does it stop helping?** A: Low α (creative/high-temp), large batch saturation, draft too slow relative to target, short outputs where TTFT dominates.
**Q: Speculation vs quantisation for latency?** A: Quantisation speeds every step and helps throughput too; speculation multiplies tokens per step for latency. They compose.
**Q: RAG workload special case?** A: Prompt-lookup/n-gram drafting excels because answers copy context spans; near-zero draft cost, high acceptance on copied text.

## Operational notes

Operationally, acceptance rate should be logged per route, model pair, and temperature band, with automatic disablement when it falls below the break-even implied by draft cost. Draft models also need lifecycle management: when the target model updates, the draft must be re-aligned or re-distilled, and acceptance re-measured before speculation is re-enabled. Treating the draft as a versioned dependency of the target, rather than an accessory, prevents silent latency regressions after model upgrades.

## Cheat sheet

- Draft proposes γ, target verifies in parallel; rejection sampling keeps distribution exact.
- E[tokens/round] = (1−α^(γ+1))/(1−α); measure α per workload.
- Latency technique: gains fade at large batch/throughput saturation.
- Draft must share tokenizer; aligned/distilled drafts raise α.
- Variants: Medusa, EAGLE, n-gram lookup, tree speculation.
- Gate speculation by batch size and acceptance monitoring.

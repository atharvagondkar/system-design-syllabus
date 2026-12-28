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

## Deep dive — derivations, edge cases and decision rules

The expected-tokens formula hides an assumption worth deriving: per-token acceptance events are treated as independent with common rate $\alpha$. Under that assumption, a round yields at least $j$ tokens exactly when the first $j-1$ drafts are accepted, and summing the tail probabilities gives $E = \sum_{j=0}^{\gamma} \alpha^{j} = (1-\alpha^{\gamma+1})/(1-\alpha)$, where the final term accounts for the bonus token sampled after full acceptance. Real acceptance is neither independent nor stationary: tokens inside a copied span, a boilerplate phrase, or a predictable code idiom accept in bursts, while a single surprising token often signals a regime where the next drafts are also wrong. The practical consequence is that mean $\alpha$ overstates gains when acceptance is bursty in the wrong direction, and the distribution of run lengths, not just the mean, should drive the choice of $\gamma$. Cost enters through the draft-to-target step-time ratio $r$; speculation only wins when:

$$\frac{1-\alpha^{\gamma+1}}{1-\alpha} > 1 + \gamma r, \qquad \gamma^{*} = \arg\max_{\gamma} \frac{E(\gamma)}{1+\gamma r}$$

Differentiating the continuous relaxation shows marginal value of extending $\gamma$ falls as $\alpha^{\gamma}$, while marginal cost stays at $r$ per extra draft token, so optimal $\gamma$ grows only logarithmically as the draft gets cheaper. Doubling draft speed does not double optimal lookahead; it adds roughly a constant. Tree speculation changes the geometry by spending verification positions on branching candidates, raising effective acceptance per round at the price of attention over a tree mask, which is why it helps most when $\alpha$ is moderate rather than already high.

Second quantified example (hypothetical): a document-QA assistant, target step 55 ms at batch 4, draft step 3 ms, so $r \approx 0.055$, measured $\alpha = 0.72$ because answers paraphrase rather than copy. With $\gamma = 4$, $E = (1-0.72^{5})/0.28 \approx 2.88$ tokens per round; round time is about $4 \times 3 + 58 = 70$ ms, giving effective TPOT near 24 ms, a 2.3x improvement. Sensitivity check: if $\alpha$ halves in effect to 0.5 after a shift to open-ended questions, $E$ falls to $(1-0.5^{5})/0.5 \approx 1.94$ and TPOT rises to about 36 ms — still a win, but a third of the benefit evaporates. If instead draft cost doubles to 6 ms per token because the draft shares a contended GPU, round time becomes 82 ms and TPOT about 28 ms at the original $\alpha$; combining both degradations gives roughly 42 ms, barely better than the 55 ms baseline once scheduling overhead is counted. Raising $\gamma$ to 8 in the degraded case adds draft time faster than expected tokens, illustrating why adaptive $\gamma$ beats a fixed setting.

Edge cases beyond the usual list: grammar-constrained or JSON-mode decoding can make draft tokens structurally invalid, collapsing acceptance unless the draft respects the same constraints. Function-calling outputs mix predictable scaffolding with unpredictable argument values, so a single $\alpha$ averaged over the response misleads; per-segment gating works better. Multi-turn chat with long context makes verification attention over the full KV cache non-trivial, so verify cost grows with context length even at fixed $\gamma$. Draft models also consume KV memory and memory bandwidth on the same device, slowing the target step they are meant to accelerate, an interaction invisible in isolated benchmarks. Finally, acceptance measured offline on logged prompts can be optimistic because production temperature, system prompts, and user mix differ; shadow measurement on live traffic is the honest estimator.

Decision rules: if $\alpha$ measured on live traffic is below the break-even implied by $r$ and chosen $\gamma$, then disable speculation for that route because it adds latency while appearing sophisticated. If batch size is large enough that decode is compute-saturated, then prefer quantisation and batching tuning over speculation, because verification positions compete with real tokens. If outputs copy context (RAG, editing, code completion), then try n-gram or prompt-lookup drafting first because near-zero draft cost tolerates modest $\alpha$. If latency SLO is strict and batch is small, then invest in a distilled draft aligned to the target, because acceptance, not draft size alone, sets the ceiling. If $\alpha$ varies strongly by segment, then adapt $\gamma$ online per request class rather than fixing it globally, because the optimum moves with predictability.

### Sources

- [Fast Inference from Transformers via Speculative Decoding](https://arxiv.org/abs/2211.17192)
- [Accelerating Large Language Model Decoding with Speculative Sampling](https://arxiv.org/abs/2302.01318)

## Cheat sheet

- Draft proposes γ, target verifies in parallel; rejection sampling keeps distribution exact.
- E[tokens/round] = (1−α^(γ+1))/(1−α); measure α per workload.
- Latency technique: gains fade at large batch/throughput saturation.
- Draft must share tokenizer; aligned/distilled drafts raise α.
- Variants: Medusa, EAGLE, n-gram lookup, tree speculation.
- Gate speculation by batch size and acceptance monitoring.

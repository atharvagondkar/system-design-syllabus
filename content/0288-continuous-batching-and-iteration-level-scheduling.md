---
title: Continuous batching and iteration-level scheduling
group: 15 · AI/ML system design
order: 288
---
# Continuous batching and iteration-level scheduling

> 15.1 LLM inference serving · Priority P0

## Definition

Continuous batching (iteration-level scheduling, from the Orca paper, productised by vLLM/TensorRT-LLM) schedules LLM generation at the granularity of a single decode iteration rather than a whole request: at each step, finished sequences leave the batch and waiting sequences join, so the GPU never idles waiting for the longest request in a static batch. It is the single most important throughput technique in modern LLM serving.

## Intuition

Static batching groups requests and runs them to completion together; a batch of 32 where most finish in 50 tokens but one needs 1,000 wastes most slots padding for 950 steps. Continuous batching treats the batch as a flowing river: every iteration is a scheduling decision, sequences enter and exit constantly, and utilisation stays high despite wildly variable output lengths.

## Diagram

```
Static batch:    [seq A][seq B....][seq C..]  pad to max length, waste
Continuous:      [step][step][step] admit/finish sequences each iteration
```

## How it works / Formal theory

The engine loop runs at decode-step frequency (every ~10–50 ms): select a set of sequences whose next token will be computed this iteration, respecting token budget (max sequences, max total tokens including prefill chunks), KV-cache capacity, and priority/fairness policy. New arrivals need prefill before joining decode; **chunked prefill** (Sarathi-style) splits long prompts into pieces mixed with decode steps so prefill does not stall ongoing generation. Scheduling policy variants: FCFS, shortest-remaining-first approximations, SLO-aware prioritisation (deadline per token), and preemption — evicting a sequence's KV cache (recompute or swap to CPU) when memory runs out, resuming later.

```
static batch utilisation ~= mean_output_len / max_output_len in batch
  lengths 50..1000, mean 200 -> ~20% useful work
continuous batching: utilisation -> limited by KV memory & token budget,
  typically 2-4x throughput vs static batching at same latency in practice
step time grows sublinearly with batch size until compute saturation:
  TPOT(batch) ~= weight_bytes / HBM_bandwidth  (flat) then rises
```

The latency-throughput frontier is the governing trade: larger batches raise tokens/s/GPU but increase TPOT and queue wait. Schedulers expose this as max batch tokens / max sequences knobs tuned per SLO class; latency-sensitive traffic runs smaller batches on separate replicas from batch workloads.

## Worked example

Hypothetical: support-chat workload, output lengths exponential-ish, mean 180 tokens, p95 700. Static batching at batch 32: expected max length in batch ~900 tokens; useful fraction ≈ 180/900 = 20%; a GPU doing 40 steps/s yields 32 × 40 × 0.2 ≈ 256 useful tokens/s. Continuous batching keeps ~32 sequences resident continuously: ~32 × 40 = 1,280 tokens/s at similar step time — 5x in this stylised maths, 2–3x after prefill interference and scheduling overhead in practice. Latency view: a short 40-token reply under static batching waits for batch formation plus full batch duration; under continuous batching it joins at the next iteration and finishes in ~1 s of decode. Capacity consequence: fleet sized on continuous-batching throughput needs proportionally fewer GPUs — the difference between a viable and unviable cost per token.

## Comparisons & trade-offs

| Scheduling | Throughput | Latency | Complexity | Notes |
| --- | --- | --- | --- | --- |
| Static batching | Low | Poor tail | Trivial | Padding waste dominates |
| Continuous batching | High | Good | Engine-internal | Industry default |
| Chunked prefill + continuous | Higher, smoother | Best TTFT/TPOT balance | Higher | Long prompts handled |
| Speculative + continuous | Higher per sequence | Lower TPOT | Draft model needed | Batch-size dependent gains |
| Priority/SLO-aware | Tunable | Protects premium tier | Policy design | Multi-tenant serving |

## Failure modes & traps

- **Batch too large for SLO**: throughput-optimal settings blow TPOT budget; tune token budget per traffic class, not globally.
- **Prefill storms**: many long prompts arriving together monopolise iterations, spiking TPOT for decoding users; chunked prefill with decode priority.
- **Preemption thrash**: admitting more sequences than KV memory holds causes evict/recompute cycles that waste more than they gain; admission control by memory.
- **Starvation**: priority scheduling without ageing leaves low-tier requests queued indefinitely under load.
- **Fairness collapse**: one tenant's long generations occupy batch slots; per-tenant sequence caps.
- Measuring throughput at batch sizes production latency SLOs would never allow — benchmark at the SLO, not the peak.

## Interview follow-ups

**Q: Why does continuous batching help more with variable lengths?** A: Static waste is mean/max length ratio; variance is exactly what iteration-level admission/elimination absorbs.
**Q: What limits batch size in practice?** A: KV-cache memory first, then step-time growth hurting TPOT, then scheduler token budget; weights are fixed cost.
**Q: How are new requests admitted without hurting ongoing decode?** A: Chunked prefill interleaved under a per-iteration token budget, reserving most budget for decode steps.
**Q: Preemption — recompute vs swap?** A: Recompute discards KV and re-prefills later (compute cost); swap copies KV to CPU memory (bandwidth cost). Choice depends on sequence length and PCIe/NVLink bandwidth.
**Q: Scheduling for mixed SLO tiers?** A: Separate replica pools per tier for isolation, or priority queues with reserved batch share; measure TTFT/TPOT per tier.

## Operational notes

In production, scheduler tuning is empirical: sweep maximum batch tokens and maximum sequences against recorded traffic shapes, plot TTFT and TPOT percentiles against throughput, and pick the knee of the curve rather than the throughput peak. Re-tune whenever model, quantisation, or traffic mix changes, because the optimal operating point moves with all three. Expose scheduler queue time separately from execution time in metrics, otherwise admission delays masquerade as slow generation.

## Deep dive — derivations, edge cases and decision rules

Model decode step time as $t(B) = a + bB$ for batch size $B$: the fixed term $a$ is weight-read time from HBM, and $bB$ captures compute and KV-attention work growing with resident sequences. Throughput is $B / t(B)$, rising with $B$ but saturating toward $1/b$, while TPOT for each sequence is $t(B)$ itself, degrading linearly. The scheduler's real decision is where on this curve to sit, and the knee — where marginal throughput per unit of added TPOT collapses — is the rational operating point for latency-sensitive traffic. Continuous batching's gain over static batching is governed by output-length variance: static utilisation is $\mathbb{E}[L] / \mathbb{E}[\max L]$ over the batch, and for heavy-tailed lengths the expected maximum grows with batch size, so larger static batches waste proportionally more, exactly where throughput was supposed to come from.

$$
\text{throughput}(B) = \frac{B}{a + bB}, \qquad \text{TPOT}(B) = a + bB, \qquad \text{static utilisation} \approx \frac{\mathbb{E}[L]}{\mathbb{E}[\max_{i \le B} L_i]}
$$

Admission control is a memory constraint disguised as a scheduling policy. Each admitted sequence will grow its KV cache by one token per step, so admitting $B$ sequences commits the engine to $B$ tokens of KV growth per iteration plus their existing lengths; admitting based on current free memory without reserving growth headroom guarantees preemption later, and preemption by recompute wastes all prefill and decode work already done for that sequence.

**Second example (hypothetical).** An engine runs with a per-iteration token budget of 8,192 and typically holds 96 decoding sequences with step time 28 ms, yielding about $96 / 0.028 \approx 3{,}430$ output tokens per second and TPOT of 28 ms. Chunked prefill admits new prompts in 512-token chunks mixed into iterations, so a 4,096-token prompt needs eight iterations to enter, adding bounded interference instead of one 4,096-token stall. Using $t(B) = a + bB$ fitted hypothetically at $a = 18$ ms and $b = 0.104$ ms, doubling resident sequences to 192 raises step time to about 38 ms and throughput to roughly 5,050 tokens per second — 47% more throughput for 36% worse TPOT. Sensitivity check: if the TPOT SLO is 30 ms, the batch cap is about $(30-18)/0.104 \approx 115$ sequences regardless of KV space; halving $b$ through kernel or quantisation improvements moves the knee out, allowing about 230 sequences at the same SLO. If output lengths double on average while arrival rate holds, resident sequences and KV pressure double by Little's law, so admission must tighten or preemption absorbs the difference wastefully.

Edge cases beyond preemption thrash: waiting-queue head-of-line blocking, where one very long prompt at the front prevents short requests behind it from being admitted under strict FCFS; priority inversion, where low-priority prefill chunks consume token budget needed by high-priority decode steps unless budget is reserved; cancellation arriving mid-iteration, leaving partially computed state that must be discarded cleanly; beam search and parallel sampling, where sibling sequences finish together and free or consume KV in correlated bursts; structured-output grammars whose per-step CPU constraint checking becomes the iteration bottleneck while the GPU waits; and fairness measured per request rather than per token, letting tenants with long generations extract far more GPU time per admitted request.

Decision rules: if TPOT has a hard SLO, then derive the batch cap from $t(B)$ at that SLO and enforce it in the scheduler, because KV capacity alone will over-admit. If prefill prompts are long relative to decode steps, then use chunked prefill with a reserved decode share of token budget, because unbounded prefill converts TTFT work into TPOT damage. If preemption rate is nonzero in steady state, then tighten admission with growth headroom, because recompute waste exceeds the throughput the extra admissions bought. If traffic mixes latency tiers, then separate pools or reserve batch share per tier, because a single queue lets batch workloads tax interactive latency. If output-length variance is low, then continuous batching gains little and simpler scheduling may suffice, because its advantage is precisely variance absorption.

### Sources

- [Yu et al. — Orca: a distributed serving system for Transformer-based generative models](https://www.usenix.org/conference/osdi22/presentation/yu)
- [NVIDIA TensorRT-LLM documentation — in-flight batching](https://nvidia.github.io/TensorRT-LLM/)

## Cheat sheet

- Schedule per iteration, not per request: sequences join/leave every decode step.
- Static waste ≈ mean/max output length; continuous batching recovers 2–4x throughput.
- Chunked prefill prevents long prompts stalling decode.
- Batch size bounded by KV memory and TPOT SLO; admission control prevents preemption thrash.
- Tune token budget per SLO class; benchmark throughput at latency target.
- Fairness: per-tenant caps, ageing against starvation.

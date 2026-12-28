---
title: Prefill vs decode phases and disaggregated serving
group: 15 · AI/ML system design
order: 290
---
# Prefill vs decode phases and disaggregated serving

> 15.1 LLM inference serving · Priority P1

## Definition

LLM inference has two computationally opposite phases. Prefill processes the whole prompt in parallel, building the KV cache — a compute-bound, matrix-matrix workload that saturates GPU FLOPs. Decode generates tokens one at a time per sequence — a memory-bandwidth-bound, matrix-vector workload that re-reads all weights per step. Disaggregated serving splits the phases onto separate GPU pools (DistServe, Splitwise, Mooncake-style systems), transferring KV cache from prefill to decode workers, so each pool can be scaled and tuned independently.

## Intuition

Running both phases on the same GPU forces interference: a long prefill stalls decode steps (TPOT spikes for everyone streaming), while decode-heavy batches leave FLOPs idle. The phases want different hardware settings too — prefill loves compute-dense GPUs and large batches, decode loves memory bandwidth and capacity. Disaggregation is specialisation: assembly line instead of one worker doing every job.

## Diagram

```
[Prefill GPUs: compute-bound] --KV transfer--> [Decode GPUs: BW-bound]
   needs NVLink/InfiniBand; size pools separately by token rates
```

## How it works / Formal theory

Arithmetic intensity separates the phases. Prefill of P tokens performs ~2 × params × P FLOPs with high data reuse; decode step for batch B performs ~2 × params × B FLOPs but must stream params bytes from HBM:

```
prefill time ~= 2 x N_params x P / GPU_FLOPS_utilised
decode step time ~= weight_bytes / HBM_bandwidth (until B large)
70B FP8: weights 70 GB, HBM 3 TB/s -> step floor ~23 ms regardless of B<=~64
prefill 8k prompt: 2 x 70e9 x 8000 = 1.12 PFLOP; at 500 TFLOP/s eff. ~2.2 s
KV transfer cost: kv_bytes = P x kv_per_token; 8k x 0.31 MB = 2.5 GB
  over NVLink 400 GB/s ~6 ms; over 25 GbE ~0.8 s (disqualifying)
```

That last line governs feasibility: disaggregation needs fast interconnect (NVLink/NVSwitch, InfiniBand/RoCE) and KV transfer overlapped with compute. Benefits: TTFT and TPOT SLOs tuned separately, prefill pool sized by prompt-token rate, decode pool by output-token rate and KV capacity, different parallelism/quantisation per pool. Costs: transfer latency, scheduling complexity, failure coupling (prefill done, decode worker dies), and stranded capacity when workload mix shifts. Chunked prefill on colocated fleets is the simpler middle path capturing much of the interference benefit.

## Worked example

Hypothetical: RAG assistant with long prompts (mean 6k tokens context) and short answers (mean 200 tokens), 500 req/s. Prefill load = 500 × 6k = 3M tokens/s; at a hypothetical 15k tokens/s/GPU effective prefill, 200 GPUs. Decode load = 500 × 200 = 100k tokens/s; at 2,500 tokens/s/GPU, 40 GPUs. Colocated fleet must satisfy both simultaneously per replica, stranding decode capacity or starving prefill. Disaggregated: 200 prefill + 40 decode GPUs, KV transfer per request 6k × 0.31 MB ≈ 1.9 GB; aggregate 500 × 1.9 GB = 950 GB/s of interconnect traffic — feasible only within NVLink domains or fat InfiniBand, which constrains placement. Flip the workload to short prompts/long generations (creative writing) and the ratio inverts; the design answer is to measure prompt:output token ratio first, then choose colocation vs disaggregation.

## Comparisons & trade-offs

| Architecture | Interference | Scaling | Complexity | Fits |
| --- | --- | --- | --- | --- |
| Colocated, naive | Severe TPOT spikes | Coupled | Low | Small scale |
| Colocated + chunked prefill | Managed | Coupled | Medium | Default choice |
| Disaggregated pools | None | Independent per phase | High | Large scale, skewed mix |
| Phase-specific hardware | None | Independent | High | Cost-optimised fleets |

## Failure modes & traps

- **KV transfer bottleneck**: slow interconnect makes disaggregation slower than colocation; bandwidth maths before architecture.
- **Pool imbalance**: traffic mix shifts (prompt lengths grow) and one pool saturates while other idles; autoscaling per pool and overflow routing needed.
- **TTFT accounting**: transfer time lands in TTFT; hiding it requires overlap/pipelining, not hope.
- **Failure coupling**: prefill result orphaned when decode assignment fails; idempotent handoff and recompute fallback.
- **Prefix cache fragmentation**: cached prefixes live on prefill workers; routing must balance affinity vs load.
- Adopting disaggregation at small scale where chunked prefill already meets SLOs — complexity without payoff.

## Interview follow-ups

**Q: Why is decode bandwidth-bound?** A: Per step, FLOPs ≈ 2·N·B but bytes read ≈ N (weights) + KV; arithmetic intensity ~B FLOP/byte, far below GPU compute:bandwidth ratio until batch is large.
**Q: When does disaggregation win?** A: Large fleet, skewed prompt:output ratio, strict TTFT and TPOT SLOs simultaneously, fast interconnect available.
**Q: Chunked prefill vs disaggregation?** A: Chunking bounds interference on one fleet with far less complexity; disaggregation removes it and enables independent scaling/hardware at transfer cost.
**Q: How is KV transferred efficiently?** A: Layer-by-layer pipelining during prefill, RDMA/NVLink direct GPU-to-GPU copies, compression/quantisation of KV in transit.
**Q: Sizing the two pools?** A: Prefill GPUs from prompt tokens/s ÷ per-GPU prefill rate; decode from output tokens/s and KV capacity; add headroom per pool independently.

## Operational notes

Migration path matters in interviews: start colocated with chunked prefill, instrument TTFT and TPOT interference, and disaggregate only when measurements show phase interference or pool-ratio waste dominating cost. Teams that disaggregate prematurely inherit KV-transfer, placement, and failure-coupling complexity while their real bottleneck was queueing or batching policy. The measured prompt-to-output token ratio, reviewed as product features change, is the trigger metric for revisiting the decision.

## Deep dive — derivations, edge cases and decision rules

The cleanest way to see why the phases diverge is arithmetic intensity, measured in FLOPs per byte moved from HBM. Prefill over $P$ prompt tokens for a model with $N$ parameters performs about $2NP$ FLOPs while reading weights once, so intensity grows with $P$ and quickly exceeds the machine balance of modern GPUs (hundreds of FLOPs per byte), making prefill compute-bound. Decode with batch $B$ performs about $2NB$ FLOPs per step but still streams roughly $N$ weight bytes plus KV reads, so intensity is approximately $B$ FLOPs per byte until $B$ reaches the hundreds. The crossover batch where decode stops being purely bandwidth-bound is therefore:

$$B^{*} \approx \frac{\mathrm{peak\ FLOPS}}{\mathrm{HBM\ bandwidth}}, \qquad T_{\mathrm{step}} \approx \max\left(\frac{W}{\mathrm{BW}}, \frac{2NB}{\mathrm{FLOPS}}\right)$$

where $W$ is weight bytes. For a hypothetical accelerator at 900 TFLOP/s and 3 TB/s, $B^{*} \approx 300$, far above the batch most latency-sensitive services run, which is why decode replicas look compute-idle yet cannot go faster. Disaggregation exploits exactly this: prefill workers can use tensor parallelism and FP8 compute aggressively, while decode workers want capacity for KV and bandwidth, possibly with less tensor parallelism because splitting decode across GPUs adds all-reduce latency to every step while only dividing the weight stream. The transfer term then decides feasibility: moving KV of $P \cdot c$ bytes must be hidden under, or small compared with, the TTFT budget, and layer-wise pipelining means transfer of early layers overlaps computation of later ones rather than serialising after prefill.

Second quantified example (hypothetical): a summarisation service with mean prompt 12,000 tokens, mean output 300 tokens, 60 requests/s, on a model whose KV costs 0.125 MiB per token. Prefill demand is 720,000 tokens/s; at a hypothetical 18,000 prefill tokens/s per GPU, that is 40 prefill GPUs. Decode demand is 18,000 output tokens/s; at 1,800 tokens/s per GPU at the TPOT SLO, 10 decode GPUs. KV transfer per request is about 1.5 GiB, aggregate roughly 90 GiB/s, comfortable inside an NVLink domain but a large fraction of a 400 Gb/s InfiniBand link per node pair if placement is careless. Sensitivity check: if prompt length doubles to 24,000 tokens at the same request rate, prefill GPUs double to 80 and transfer doubles to about 180 GiB/s, while decode is unchanged — a colocated fleet would have to grow everywhere, stranding decode capacity. If output length instead doubles to 600 tokens, decode GPUs double to 20 and prefill stays at 40, so the optimal pool ratio flips from 4:1 to 2:1; a fleet hard-wired to yesterday's ratio wastes a quarter of its GPUs after such a product change.

Edge cases beyond the usual list: prefix-cache hits make effective prefill length much smaller than nominal prompt length, so sizing prefill pools on raw prompt tokens overprovisions when hit rates are high and underprovisions after a template change destroys hits. Speculative decoding shifts work between phases, since verification is a small prefill-like pass on decode workers, partially re-coupling the pools. Chunked prefill with very small chunks can degrade prefill efficiency through kernel launch and attention overheads, so interference is traded against total throughput, not eliminated free. Decode pools also fail differently: losing a decode worker destroys live KV for many streaming users, whereas losing a prefill worker usually costs one recomputed prompt, arguing for asymmetric redundancy. Finally, autoscaling signals lag because model loading takes minutes, so pool ratios must be provisioned for forecast mix, not reacted to minute-level spikes.

Decision rules: if prompt-to-output ratio is near balanced and fleet size is small, then stay colocated with chunked prefill because transfer and scheduling complexity buys little. If one phase dominates cost by more than about 3:1 and interconnect exceeds KV transfer demand with headroom, then disaggregate because independent scaling repays the handoff. If TTFT SLO is tight but TPOT is loose, then spend on prefill parallelism and prefix caching rather than decode replicas, because queueing plus prefill owns TTFT. If TPOT p99 is the binding SLO, then isolate decode from prefill interference first, by chunking or disaggregation, because a single long prefill otherwise taxes every streaming user. If interconnect is Ethernet-class only, then do not disaggregate long-context workloads, because transfer time will exceed the interference it removes.

### Sources

- [DistServe: Disaggregating Prefill and Decoding for Goodput-optimized Large Language Model Serving](https://arxiv.org/abs/2407.05957)
- [Splitwise: Efficient Generative LLM Inference Using Phase Splitting](https://arxiv.org/abs/2311.18677)

## Cheat sheet

- Prefill: compute-bound, parallel; decode: bandwidth-bound, sequential per sequence.
- Step-time floor = weight_bytes / HBM bandwidth; prefill time = 2·N·P / FLOPS.
- Disaggregation: separate pools, KV transfer over NVLink/IB only — check transfer maths.
- Prompt:output token ratio decides pool sizes and whether to disaggregate.
- Chunked prefill is the colocated compromise; start there.
- SLOs: TTFT owned by prefill+queue, TPOT owned by decode batching.

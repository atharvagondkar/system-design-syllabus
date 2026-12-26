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

## Cheat sheet

- Prefill: compute-bound, parallel; decode: bandwidth-bound, sequential per sequence.
- Step-time floor = weight_bytes / HBM bandwidth; prefill time = 2·N·P / FLOPS.
- Disaggregation: separate pools, KV transfer over NVLink/IB only — check transfer maths.
- Prompt:output token ratio decides pool sizes and whether to disaggregate.
- Chunked prefill is the colocated compromise; start there.
- SLOs: TTFT owned by prefill+queue, TPOT owned by decode batching.

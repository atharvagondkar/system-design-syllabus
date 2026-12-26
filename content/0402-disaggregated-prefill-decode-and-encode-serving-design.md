---
title: Disaggregated prefill/decode (and encode) serving design
group: 17 · Latest AI systems design
order: 402
---
# Disaggregated prefill/decode (and encode) serving design

## Definition
Disaggregated serving splits LLM inference phases onto separate GPU pools: prefill workers process prompts and produce KV cache, decode workers generate tokens using that KV, transferred over high-speed interconnect. Encode disaggregation similarly separates multimodal encoders (vision/audio) from the language model. The alternative, colocated serving, runs all phases on the same GPUs with a shared scheduler. Systems such as DistServe, Splitwise, Mooncake and vLLM's disaggregated connectors implement variants of this split.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| prefill pool       | --> | KV transfer        | --> | decode pool        |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- encode pool (multimodal) ----+
```

## Intuition
Prefill and decode are different workloads sharing one GPU badly. Prefill is compute-bound, bursty and parallel; decode is memory-bandwidth-bound, steady and latency-sensitive. Colocated, long prefills stall decodes (TPOT spikes) and decode batches waste compute that prefill could use. Disaggregation lets each pool be sized, scheduled and even hardware-matched independently — at the cost of moving KV cache between pools and running a more complex system.

## How it works / Formal theory
Request flow: router sends request to a prefill worker; it computes KV for the prompt (using prefix cache where possible); KV blocks transfer to a chosen decode worker (RDMA/NVLink-class interconnect, e.g. via NIXL-style transfer libraries); decode worker admits the request into its batch and streams tokens. Scheduling decisions: prefill/decode pool ratio from workload mix (input-heavy RAG needs more prefill capacity; chat with long outputs needs more decode), placement to balance decode load and KV memory, and transfer pipelining — sending KV layer-by-layer as prefill computes it, so transfer overlaps compute.

KV transfer size is the central cost:

```
KV bytes = tokens * 2 * layers * kv_heads * head_dim * bytes/elem
30k-token prompt, ~327KB/token (large GQA model, FP16) ≈ 9.8GB
at 100GB/s effective interconnect ≈ 100ms; at 12.5GB/s (100GbE) ≈ 800ms
```

That maths dictates hardware: disaggregation shines with fast intra-cluster interconnect and long prompts; on slow networks transfer eats the gains. Benefits: independent scaling and autoscaling per phase, decode pools protected from prefill interference (stable TPOT), prefill pools run large efficient batches, heterogeneous hardware (compute-dense GPUs for prefill, bandwidth/memory-optimised for decode), and encode pools sized for image/audio throughput.

Costs and risks: KV transfer bandwidth and latency, more moving parts (router, transfer layer, two schedulers), load imbalance (hot decode worker with full KV memory), failure handling mid-transfer, and reduced statistical multiplexing — idle prefill capacity cannot help decode and vice versa. Chunked prefill on colocated GPUs captures part of the benefit with far less complexity, so disaggregation must beat that baseline, not naive colocation.

## Worked example
Hypothetical: a document-analysis API with median 18k input tokens and 600 output tokens. Colocated with chunked prefill: TPOT p99 180ms, TTFT p95 3.8s, tokens/sec/GPU limited by interference. Disaggregated design: prefill:decode GPU ratio 1:2 based on measured phase load, RDMA interconnect, layer-pipelined KV transfer adding ~90ms median. Result: TPOT p99 70ms, TTFT p95 2.9s, fleet tokens/sec up 31% at SLO, and decode pool autoscaling tracks output load independently during report-generation peaks. A smaller chat workload evaluated in parallel stays colocated: short prompts make transfer overhead proportionally large and chunked prefill already meets SLOs. Encode disaggregation is added later for screenshot-heavy traffic, with vision encoders on cheaper GPUs feeding embeddings to prefill workers.

Scheduling across pools is a research-grade problem in production clothing: the router must predict decode load from prompt characteristics, balance KV memory across decode workers, and avoid prefill workers becoming the bottleneck during input-heavy bursts. Autoscaling each pool on its own queue signal, with ratio guardrails, handles diurnal mix shifts. Observability must join the phases — a request's prefill wait, transfer time and decode performance in one trace — or each pool optimises locally while end-to-end latency suffers.

## Comparisons & trade-offs
| Aspect | Colocated + chunked prefill | Disaggregated |
|---|---|---|
| TPOT stability | Good, some interference | Best, isolated decode |
| Scaling | Whole-replica only | Per-phase pools |
| Hardware fit | One GPU type | Heterogeneous per phase |
| Complexity | Scheduler feature | Router + KV transfer + 2 pools |
| Network need | Modest | High-bandwidth interconnect |
| Failure modes | Simpler | Transfer/placement failures |
| Best workload | Short/mixed prompts | Long prompts, strict TPOT |

## Failure modes & traps
- Disaggregating over slow interconnect; KV transfer latency exceeds interference saved.
- Pool ratio guessed instead of measured from phase load; one pool saturates while the other idles.
- Decode placement ignoring KV memory, creating hot workers that preempt while others have space.
- No pipelining: waiting for full prefill before transfer serialises the two costs.
- Comparing against naive colocation instead of chunked-prefill baseline, overstating gains.
- Encode path forgotten: vision encoding on decode GPUs reintroduces interference.

## Interview follow-ups
**Q: When does disaggregation win?** A: Long prompts, strict TPOT SLOs, fast interconnect, phase loads that scale differently; prove it against chunked-prefill colocation.
**Q: How do you size pools?** A: Measure prefill token rate and decode concurrency at SLO from production mix; ratio follows phase load, revisited as mix shifts.
**Q: KV transfer cost estimation?** A: Tokens × KV bytes/token ÷ effective interconnect bandwidth, with layer pipelining to overlap.
**Q: Failure mid-transfer?** A: Retry prefill or resume transfer idempotently; request state machine must tolerate worker loss before decode admission.
**Q: Encode disaggregation rationale?** A: Vision/audio encoders have different compute profiles; separate pools prevent interference and allow cheaper hardware.

## Cheat sheet
- Split prefill (compute-bound) and decode (bandwidth-bound) onto separate pools; transfer KV.
- Wins with long prompts, strict TPOT, fast interconnect; must beat chunked prefill.
- Size pools from measured phase load; pipeline KV transfer layer-by-layer.
- Watch decode placement/KV balance and transfer tail latency.
- Encode pools similarly isolate multimodal encoders.

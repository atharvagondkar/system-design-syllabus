---
title: GPU and serving telemetry: utilisation, queueing, KV-cache pressure
group: 17 · Latest AI systems design
order: 397
---
# GPU and serving telemetry: utilisation, queueing, KV-cache pressure

## Definition
GPU and serving telemetry is the infrastructure measurement layer for LLM inference: GPU compute and memory utilisation, request queueing, batch composition, KV-cache occupancy and eviction, prefix-cache hit rates, and per-engine throughput/latency counters exported by serving systems such as vLLM, SGLang or TensorRT-LLM. It explains why user-visible latency and cost move, and when the fleet is about to saturate.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| GPU fleet          |     | utilisation/queue/ |     | autoscale / route  |
|                    | --> | KV telemetry       | --> |                    |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- capacity plan ----+
```

## Intuition
"GPU utilisation 95%" is nearly meaningless for LLM serving: decode is memory-bandwidth-bound, so SM utilisation can look modest while the GPU is effectively full, and a busy GPU can still be wasting work on preemptions and recomputation. The signals that matter are queue wait, running vs waiting requests, KV-cache pressure, and tokens per second per GPU at a given latency SLO — the serving system's own view of its bottlenecks.

## How it works / Formal theory
Core signals: running requests, waiting (queued) requests, queue wait time distribution; prefill vs decode token throughput; KV-cache usage fraction, blocks allocated/free, evictions and preemptions (requests evicted and recomputed or swapped); prefix-cache hit rate; batch size distribution; time per output token by batch size; GPU memory used, SM activity, memory bandwidth proxies, power/temperature throttling; engine-level counters for aborted/finished requests by finish reason.

Queueing theory frames saturation: as utilisation ρ approaches 1, wait time grows roughly as 1/(1-ρ). LLM serving complicates this because service time varies enormously with input/output length, so head-of-line blocking by long prefills hurts short requests unless chunked prefill and priority scheduling intervene. Little's law (L = λW) connects concurrency, arrival rate and latency for capacity checks.

KV-cache pressure is the distinctive LLM bottleneck: each running request holds KV for its full context; when cache fills, the scheduler cannot admit new requests or must preempt running ones, wasting computed work. Rising preemptions with flat throughput means the fleet is memory-bound, not compute-bound — fixes are more GPUs, shorter contexts, KV quantisation, prefix sharing, or admission control, not faster kernels.

```
tokens_per_sec_per_gpu at SLO = the capacity unit that matters
preemption_rate > ~1% of requests  -> KV pressure is costing real work
queue_wait_p95 rising while decode TPOT flat -> admission/prefill bound
TPOT rising with batch size -> decode bandwidth saturation
```

Alerting: page on queue wait burn and preemption spikes; ticket on prefix-cache hit-rate decay (often a routing or prompt-change regression), GPU memory fragmentation, and thermal throttling. Dashboards should join serving telemetry with request telemetry (TTFT/TPOT by segment) so infra signals map to user impact. Engine metrics via Prometheus-style exporters are standard; scrape intervals of 5–15s suit alerting, with per-request trace data for forensics.

Capacity planning uses these signals directly: measure max sustainable tokens/sec/GPU at SLO for your length mix, then fleet size = peak token rate / that figure, plus headroom for bursts, failures and deployment churn. Re-measure after every model, quantisation or engine change — the number moves.

## Worked example
Hypothetical: TTFT p95 for a chat API rises from 0.9s to 3.4s at peak while TPOT is unchanged. Serving telemetry: waiting requests spike to 180, KV-cache usage pinned at 99%, preemptions 4% of requests, prefix-cache hit rate down from 62% to 31% after a prompt-template change moved a per-user field to the front of the system prompt, destroying prefix sharing. Effective capacity fell because every request now prefills ~3k unshared tokens and holds more KV. Fixes: move dynamic fields after the shared prefix, restore hit rate to 58%, TTFT p95 back to 1.1s; add alerts on hit-rate decay and preemption rate. The incident was invisible in GPU utilisation, which sat at ~88% throughout.

## Comparisons & trade-offs
| Signal | Diagnoses | Misleading when |
|---|---|---|
| GPU SM utilisation | Compute saturation | Decode is bandwidth-bound |
| Queue wait / waiting requests | Admission saturation | Length mix shifts |
| KV-cache usage + preemptions | Memory pressure, wasted work | Large cache masks admission limits |
| Prefix-cache hit rate | Sharing/routing regressions | Traffic mix changes legitimately |
| Tokens/sec/GPU at SLO | True capacity | Compared across length mixes |
| Batch size | Throughput/latency trade-off | Ignores prefill interference |

## Failure modes & traps
- Alerting on GPU utilisation while users suffer queueing at "healthy" utilisation.
- Ignoring preemptions: throughput looks fine, but recomputed work inflates cost and tail latency.
- Prefix-cache hit rate unmonitored; prompt or routing changes silently halve capacity.
- Averages over length mixes hiding long-context requests starving short ones.
- No join between infra telemetry and per-request latency, so impact cannot be attributed.
- Capacity planned from vendor tokens/sec figures measured on different length distributions.

## Interview follow-ups
**Q: TTFT up, TPOT flat, GPU util flat — where do you look?** A: Queue wait, KV pressure/preemptions, prefix hit rate, input-length shift, admission limits.
**Q: What does preemption tell you?** A: KV memory is the binding constraint; work is being discarded/recomputed. Fix capacity, context, quantisation or admission.
**Q: Capacity unit for fleet sizing?** A: Sustainable tokens/sec/GPU at latency SLO for your actual length mix, plus headroom; re-measure per model/engine change.
**Q: Why is GPU utilisation a weak signal?** A: Decode is memory-bandwidth-bound; SM activity does not capture bandwidth or KV limits.
**Q: Protect short requests from long prefills?** A: Chunked prefill, priority/length-aware scheduling, separate pools by length class.

## Cheat sheet
- Watch queue wait, running/waiting, KV usage, preemptions, prefix hit rate, tokens/sec/GPU at SLO.
- Wait time explodes as utilisation → 1; length variance causes head-of-line blocking.
- Preemptions = KV-bound; fixes are capacity/context/quantisation/admission.
- Join infra signals to TTFT/TPOT by segment; alert on hit-rate decay.
- Size fleets from measured tokens/sec/GPU at SLO on your length mix.

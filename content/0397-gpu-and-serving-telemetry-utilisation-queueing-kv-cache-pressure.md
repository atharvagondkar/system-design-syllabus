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

## Deep dive — derivations, edge cases and decision rules

### Capacity from KV arithmetic, not utilisation

A serving GPU admits concurrency until one of three ceilings binds: compute, memory bandwidth, or KV space. The KV ceiling is derivable from model geometry. Bytes per token equal $2\,L\,H_{kv}\,d\,b$ for $L$ layers, $H_{kv}$ KV heads, head dimension $d$ and $b$ bytes per element. Dividing usable KV memory by that figure gives resident tokens; dividing again by mean context length gives the concurrency the memory system can actually hold:

$$
C_{\text{KV}}=\frac{M_{\text{KV}}}{2\,L\,H_{kv}\,d\,b\;\bar n_{\text{ctx}}}.
$$

Queueing then converts headroom into latency. In the simplest $M/M/1$ intuition, mean wait scales as $\rho/(1-\rho)$ times service time, so moving utilisation $\rho$ from 0.80 to 0.90 raises the multiplier from 4 to 9, and 0.95 gives 19. Real schedulers with continuous batching soften this, but the convexity is real: the last increment of throughput is bought with disproportionate queue wait, which is why tokens per second must always be quoted at a latency SLO.

Take a hypothetical advertising-copy generator running a 32-layer model with 8 KV heads, head dimension 128 and FP16 KV. Bytes per token are $2\times32\times8\times128\times2=131{,}072$, about 128 KiB. With 38 GB reserved for KV on each GPU, resident capacity is roughly 290,000 tokens. At a mean live context of 2,400 tokens, that is about 121 concurrent requests, before prefix sharing. If a product change adds brand-guideline documents and mean context rises to 4,800 tokens, concurrency halves to about 60 even though request rate and output length are unchanged. Sensitivity runs the other way with FP8 KV: bytes per token halve, resident tokens double, and the binding constraint may move to decode bandwidth, at which point TPOT rather than preemption becomes the signal to watch. Prefix sharing complicates the division because shared blocks count once; effective capacity is resident tokens divided by unshared tokens per request, so hit rate belongs inside the capacity formula, not beside it.

Preemption waste can be priced similarly. If 3% of requests are preempted after generating an average of 40% of a 500-token output, recomputed decode work is roughly $0.03\times200=6$ tokens per admitted request on average, plus repeated prefill of their contexts, which usually dominates. A fleet can therefore show healthy output throughput while burning several percent of capacity on work that is thrown away, and tail latency suffers because preempted requests restart behind newer arrivals unless priority is preserved.

Telemetry blind spots follow. Scrape intervals of 15 seconds average away bursts that queue users for two seconds. Per-GPU gauges hide a single hot replica behind fleet means, so percentiles across replicas matter. Power or thermal throttling presents as mysteriously worse TPOT at identical batch size. Fragmentation can leave free blocks scattered so that a long request cannot allocate despite apparently sufficient total space.

Rules: if KV usage is pinned high and preemptions exceed about 1% of requests, then treat the fleet as memory-bound and add capacity, shorten contexts, quantise KV or tighten admission before tuning kernels. If queue wait rises while KV usage is moderate, then prefill throughput or routing imbalance is the suspect. If TPOT degrades at fixed batch size on some replicas only, then check throttling and noisy neighbours. If mean context grows by more than 20% after a prompt change, then recompute $C_{\text{KV}}$ and re-derive fleet size before the next peak rather than discovering the new ceiling in production.

Autoscaling signals should anticipate KV exhaustion rather than react to queueing alone. Projected minutes until KV saturation can be estimated from net block allocation rate: free blocks divided by allocation minus release per second. If that projection falls below replica startup time, scale-out must already be under way, because a cold replica also needs model loading and prefix warming before it relieves pressure. If allocation rate spikes from a prompt-length shift rather than request growth, then admission limits or length-based routing may restore headroom faster than new capacity can arrive.

### Sources
- [vLLM production metrics documentation](https://docs.vllm.ai/en/latest/design/metrics/)
- [Efficient Memory Management for Large Language Model Serving with PagedAttention](https://arxiv.org/abs/2309.06180)

## Cheat sheet
- Watch queue wait, running/waiting, KV usage, preemptions, prefix hit rate, tokens/sec/GPU at SLO.
- Wait time explodes as utilisation → 1; length variance causes head-of-line blocking.
- Preemptions = KV-bound; fixes are capacity/context/quantisation/admission.
- Join infra signals to TTFT/TPOT by segment; alert on hit-rate decay.
- Size fleets from measured tokens/sec/GPU at SLO on your length mix.

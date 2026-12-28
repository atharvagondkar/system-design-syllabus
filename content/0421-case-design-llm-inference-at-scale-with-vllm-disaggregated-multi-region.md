---
title: Case: design LLM inference at scale with vLLM (disaggregated, multi-region)
group: 17 · Latest AI systems design
order: 421
---
# Case: design LLM inference at scale with vLLM (disaggregated, multi-region)

> 17.9 Latest AI case playbooks · Priority P0

## Prompt and objective

Design LLM inference at scale with vLLM: serve a 70B-class open model (plus a small 8B router/summariser) to 50k concurrent users across three regions, p95 time-to-first-token (TTFT) under 800 ms, p95 inter-token latency under 60 ms, 99.9% availability, and cost per million output tokens minimised without breaching latency. Workloads mix chat, RAG generation and batch summarisation (hypothetical figures throughout).

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| global requests    |     | regional vLLM      |     | GPU pools          |
|                    | --> | (disaggregated)    | --> |                    |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- failover / capacity ----+
```

## Clarifying questions to ask first

- Model sizes, context lengths, and quantisation tolerance — FP8/INT8 acceptable for which traffic?
- Traffic shape: peak tokens/s, prompt:output ratio, diurnal pattern, burst factor?
- Latency definition: TTFT vs end-to-end, streaming assumed, per-tenant SLO tiers?
- GPU supply: owned vs cloud, spot tolerance, regions with capacity, interconnect (NVLink/InfiniBand) available?
- Prefix sharing: how much shared system prompt / RAG context exists for prefix caching to exploit?

## Structure of the answer

Layers: global routing (region + tenant + model), per-region gateway (auth, rate limits, admission control), inference pools split by model and SLO tier, and within a pool, vLLM replicas with continuous batching, PagedAttention KV-cache management, prefix caching, and optionally disaggregated prefill/decode. Then capacity maths, autoscaling signals, and failure handling.

## Quantified model solution

Why vLLM: continuous batching admits requests at iteration granularity instead of waiting for a whole batch; PagedAttention pages the KV cache like virtual memory, cutting fragmentation waste from ~60–80% (static allocation) to under ~4%, which directly raises batch size and throughput. Prefix caching reuses KV blocks for shared system prompts/RAG boilerplate.

Hypothetical capacity maths: a 70B model in FP8 ≈ 70 GB weights; on 2×80 GB GPUs with tensor parallelism TP=2, ~70 GB remains for KV cache. KV per token for a GQA model with 80 layers, 8 KV heads, head-dim 128, fp8 KV: `2 (K+V) × 80 × 8 × 128 × 1 byte ≈ 164 KB/token`. 70 GB KV ≈ 425k tokens resident — e.g. 100 concurrent requests × 4k context. Decode is memory-bandwidth bound: each step reads all weights, so larger batches amortise that read; expect (hypothetical) 2,500–4,000 output tok/s per replica at moderate batch, falling per-request latency as batch grows — the throughput/latency frontier you tune with `max_num_seqs` and a token budget per step.

Demand: 50k concurrent users, 10% actively generating, 30 tok/s per stream → 150k output tok/s peak; at 3k tok/s per replica → 50 replicas, +30% headroom and N+1 per AZ → ~70 replicas (140 GPUs) split across regions by user gravity. Prefill is compute-bound and spiky with long RAG prompts; decode is bandwidth-bound and steady — that asymmetry motivates disaggregation: prefill pool (compute-optimised, larger TP) streams KV blocks to decode pool over fast interconnect. Disaggregate only when prompt lengths are long and TTFT SLOs tight; otherwise the KV-transfer complexity and failure modes cost more than they save.

Scheduling: admission control with per-tenant token buckets; priority queues (interactive > batch); batch jobs fill valleys and preempt first. Speculative decoding with a small draft model can give 1.5–2.5× decode speedup when acceptance rates are high; measure per workload. Autoscale on queued tokens and KV-cache utilisation, not GPU % — a replica at 95% KV occupancy is full even if SMs look idle. Scale-to-zero only for the 8B tier; 70B cold start (weight load + CUDA graphs) is minutes, so keep warm pools and pre-pull weights to local NVMe.

Multi-region: route by latency + capacity, pin sessions where prefix cache warmth matters, replicate only weights and config — KV state never crosses regions; failover sheds batch traffic first, then degrades 70B requests to the 8B model with a visible quality flag rather than queueing unboundedly.

## Two alternates, and when each wins

**Managed model APIs**: win below a sustained utilisation threshold (roughly, when GPUs would idle >50% of the day) and when model choice changes monthly. **Self-hosted vLLM**: wins at steady high volume, strict residency, fine-tuned weights, or when per-token API pricing exceeds amortised GPU cost — compute the crossover explicitly with utilisation in the denominator. TensorRT-LLM/SGLang are engine alternates: TRT-LLM for max single-model throughput on NVIDIA, SGLang when structured generation / prefix-heavy agent workloads dominate.

## Scaling and cloud mapping

AWS: EKS with GPU node pools (p5/g6e class), Karpenter, S3 weight distribution, ALB + custom router. GCP: GKE with A3/A4 nodes, Cloud Storage, global external LB. Azure: AKS with ND-series, Blob storage, Front Door. On every cloud: reserve baseline capacity (reservations/committed use), burst on spot for batch tier only, and treat GPU quota as a launch-blocking dependency requested months ahead.

## Traps

Sizing on requests/s instead of tokens; ignoring KV-cache as the real concurrency limit; TP across nodes without NVLink (all-reduce over Ethernet kills decode); autoscaling on CPU/GPU utilisation; one pool for interactive and batch; no admission control, so overload becomes timeouts for everyone; quantising without eval gates.

## Interview follow-ups

**Q: TTFT p95 breaches but decode is fine. Diagnose.** A: Prefill queueing — long prompts head-of-line block; chunked prefill, prefill/decode disaggregation, or prompt-length-based routing.

**Q: How does prefix caching change routing?** A: Route by prefix hash for cache affinity, balanced against load; measure hit rate — a shared 2k-token system prompt can halve prefill cost.

**Q: A GPU node dies mid-generation.** A: Requests on that replica fail; gateway retries idempotent generations on another replica, streaming clients resume with the partial output as context; no attempt to migrate KV state.

**Q: When is TP=4 worse than TP=2?** A: When interconnect bandwidth makes all-reduce per layer dominate; decode steps are small, so communication latency, not FLOPs, sets the floor.

**Q: Prove self-hosting is cheaper.** A: Cost per million tokens at measured utilisation including idle headroom, ops, and egress — compare against API price at the same SLO, not peak throughput.

## Rubric and 60–90s closing

Strong answers do KV-cache and tokens/s maths, separate prefill from decode economics, schedule by SLO tier with admission control, and name the utilisation crossover vs APIs. Close: "vLLM pools sized by KV memory and output tokens, continuous batching with prefix caching, disaggregation only where TTFT demands it, and routing that sheds batch before interactive — latency protected by admission control, cost by utilisation."

## Primary sources


- AWS Documentation, Choosing an AWS compute service (EC2, Lambda, ECS/EKS, Fargate, Batch): https://docs.aws.amazon.com/decision-guides/latest/decision-guides/choosing-aws-compute-service.html?tag=sekin0c-20
- Google Cloud Documentation, Select a managed container runtime environment (Cloud Run incl. functions, GKE Autopilot): https://cloud.google.com/architecture/select-managed-container-runtime-environment
- Microsoft Learn, Comparing AKS with other Azure container options (AKS Automatic, Container Apps, Functions): https://learn.microsoft.com/en-us/azure/aks/compare-container-options-with-aks
- Google Cloud Documentation, Gemini Enterprise Agent Platform name changes (Vertex AI -> Agent Platform, Agent Engine -> Agent Runtime, Vertex AI Search -> Agent Search, Vector Search 2.0 -> Agent Retrieval): https://cloud.google.com/gemini-enterprise-agent-platform/vertex-ai-name-changes
- Microsoft Learn, What is Foundry IQ? (Azure AI Search is now Foundry IQ; agentic retrieval): https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/what-is-foundry-iq

## Deep dive — derivations, edge cases and decision rules

Consider a different traffic class from the chat sizing above: contract review, where each request carries a $32{,}000$-token prompt, emits only $400$ tokens, and arrives at $18$ requests/s during a filing deadline. Prefill dominates. For a dense transformer, prefill work is approximately $2N$ FLOPs per prompt token before attention's quadratic term, with $N=70\times10^9$ parameters here. Attention adds a term growing with context length $L$, so doubling $L$ more than doubles prefill latency once $L$ is large, while decode cost per emitted token barely moves.

$$T_{\text{prefill}}\approx \frac{2NL+\alpha L^2}{\eta F},\qquad B_{\text{KV}}=L\cdot b_{\text{token}}$$

With hypothetical effective throughput $\eta F=5\times10^{14}$ FLOP/s per replica and ignoring $\alpha L^2$, one prompt needs $2(70\times10^9)(32{,}000)=4.48\times10^{15}$ FLOPs, or about $9.0$ s of replica compute. At $18$ requests/s that is $162$ replica-equivalents devoted to prefill alone, before queueing headroom. Sensitivity is brutal: halving prompts to $16{,}000$ tokens halves that term to roughly $81$ replicas, whereas a $25\%$ prefix-cache hit on shared boilerplate cuts unique prefill to $24{,}000$ tokens and the fleet to about $122$. Conversely, if deadline traffic rises to $25$ requests/s, prefill demand becomes $225$ replica-equivalents; adding decode replicas would do nothing for time-to-first-token.

Disaggregation now has a measurable price. Using $b_{\text{token}}=164$ KB from the earlier KV estimate, transferring one prompt's KV state moves $32{,}000\times164\text{ KB}\approx5.25$ GB. Over a hypothetical $50$ GB/s effective interconnect that takes $0.105$ s, acceptable beside $9$ s of prefill; over $5$ GB/s Ethernet it takes $1.05$ s and can erase the scheduling gain. The transfer also competes with tensor-parallel collectives if networks are shared, so bandwidth must be measured under load, not read from a link specification. Chunked prefill is the cheaper middle path when prompts are long but arrivals are smooth: interleaving $2{,}048$-token prefill chunks with decode steps bounds head-of-line blocking, at some throughput cost from smaller kernels.

Edge cases cluster around tails rather than averages. A single $128{,}000$-token exhibit can occupy KV space equal to four ordinary contracts and, if admitted naively, evict prefix blocks that were serving many tenants. Preemption by recomputation is especially wasteful for long prompts, because discarded work scales with $L$; swapping KV to CPU memory may be slower per byte yet preserve that expensive prefill. Speculative decoding also changes character here: with only $400$ output tokens, even a perfect $2\times$ decode gain saves little end-to-end time, while draft-model memory steals KV capacity. Finally, regional failover is not fungible when documents are residency-pinned, so spare prefill capacity must exist inside the permitted region.

Decision rules follow from the ratios. If mean unique prompt length exceeds roughly $8{,}000$ tokens and prefill exceeds $60\%$ of replica-seconds, then evaluate disaggregated prefill; if KV transfer time exceeds $15\%$ of prefill time, then keep pools colocated or upgrade interconnect first. If prefix hit rate is below $10\%$, then do not pay routing complexity for cache affinity. If p95 prompt length is more than $4\times$ the median, then route by length class and reserve a long-context pool. If output length is under $500$ tokens, then spend optimisation effort on prefill and admission control before speculative decoding.

One more sensitivity deserves a number: admission control by token budget rather than request count. If the gateway admits $18$ requests/s regardless of prompt length, a shift in mix from $16{,}000$- to $48{,}000$-token prompts triples prefill load while dashboards based on requests/s look unchanged. Metering admitted unique tokens per second, with per-tenant buckets, makes that shift visible and sheddable. Reserve perhaps $15\%$ of prefill capacity for interactive traffic so batch contract reviews cannot starve chat; when batch queues exceed an age threshold, degrade by truncating exhibits with explicit warnings rather than silently queueing past the filing deadline. Measure cost per reviewed contract, not per token alone, because prefix reuse and prompt mix move that figure independently.

### Sources
- [PagedAttention paper](https://arxiv.org/abs/2309.06180)
- [vLLM documentation](https://docs.vllm.ai/en/latest/)

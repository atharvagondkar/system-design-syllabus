---
title: Managed model API vs self-hosted vLLM on GPU node pools, per cloud
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 466
---

## Definition

Managed model APIs, such as Bedrock, Gemini Enterprise Agent Platform (formerly Vertex AI)/Gemini, and Foundry model endpoints, sell inference by the token with provider-operated capacity. Self-hosted vLLM runs open-weight models on GPU node pools you operate, on EKS, GKE, or AKS, or on plain GPU VMs, exposing an OpenAI-compatible endpoint with continuous batching and PagedAttention KV-cache management. The choice is a build-versus-buy decision about capacity risk: the API converts inference into a variable cost with quota limits; self-hosting converts it into a fixed fleet whose utilisation, reliability, and upgrade cadence you own.

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           | Managed model API vs self-hosted vLLM  |
           |      on GPU node pools, per cloud      |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

Token pricing looks expensive until you price an idle GPU. A managed API charges only when requests arrive, scales to zero, and absorbs spikes up to quota. A self-hosted fleet charges for every GPU-hour whether busy or not, so its unit cost is excellent at high steady utilisation and terrible at low or spiky utilisation. The crossover is an arithmetic question about your traffic shape, model size, and latency target, plus a staffing question about who patches CUDA drivers at 3 a.m.

## How it works / Formal theory

Compute self-hosted cost per million tokens from measured throughput, not vendor peak numbers:

```text
tokens_per_gpu_hour   = sustained_output_tokens_per_sec x 3600 x utilisation
cost_per_1M_tokens    = gpu_hour_price / tokens_per_gpu_hour x 1,000,000
breakeven_utilisation = managed_price_per_token / self_hosted_cost_at_100pct
```

Measure throughput at your latency target: time to first token and inter-token latency degrade as batch size grows, so the throughput that matters is at the p95 latency your product allows, with your prompt-length distribution. vLLM tuning levers include max number of sequences, KV-cache size and quantisation, prefix caching for shared system prompts, tensor parallelism for large models across GPUs, and speculative decoding where a draft model fits. Fleet design adds autoscaling on queue depth or KV-cache pressure rather than CPU, model loading time in scale-out (weights are tens to hundreds of GB), and multi-AZ placement with capacity reservations for scarce GPU types.

Managed APIs shift those problems to quota and price: tokens-per-minute limits per model and region, provisioned throughput for guaranteed capacity, and batch APIs at discount for offline work. Data terms also differ: self-hosting keeps prompts inside your VPC by construction; managed APIs need contractual and regional verification.

## Worked example

Hypothetical: an open-weight 32B model serves a support copilot. One GPU node at $3.20 per hour sustains 900 output tokens per second at the latency target when busy. At 50% average utilisation that is 900 x 3600 x 0.5 = 1.62M tokens per GPU-hour, so cost is about $1.98 per million output tokens. At 15% utilisation it rises to about $6.60 per million. If the managed equivalent costs $4 per million output tokens, self-hosting wins above roughly 25% sustained utilisation and loses below it. The team also counts one engineer-quarter per year for fleet operations. Decision: managed API for the spiky daytime product, self-hosted fleet for the steady overnight batch summarisation where utilisation holds near 80%.

## Comparisons & trade-offs

| Dimension | Managed model API | Self-hosted vLLM |
|---|---|---|
| Cost shape | Per token, scales to zero | Fixed GPU fleet, utilisation-sensitive |
| Scaling | Quota-bound, provider capacity | Autoscale within your GPU quota/reservations |
| Model choice | Provider catalogue, latest first-party | Any open weights, your upgrade timing |
| Data control | Contract + region controls | Inside your VPC by construction |
| Operations | Provider patches and capacity | You own drivers, vLLM, capacity, on-call |
| Latency tuning | Limited knobs | Batching, quantisation, prefix cache, placement |

Per cloud, the GPU supply differs: AWS offers the widest instance variety, GCP ties TPUs and GPUs to its AI stack, Azure couples GPU fleets with OpenAI model access; in all three, GPU quota and zonal capacity are the practical constraint.

## Failure modes & traps

- Breakeven computed at 100% utilisation with peak benchmark throughput, then real traffic averages 12%.
- Scale-out that takes 10 minutes to load weights while the queue melts; pre-warm or keep a floor fleet.
- KV-cache exhaustion under long prompts causing preemptions and latency cliffs that small-prompt tests never showed.
- Single-AZ GPU fleet with no reservation, unable to replace failed nodes during regional scarcity.
- Ignoring egress and gateway costs around a managed API, or ignoring engineer time around self-hosting.
- Model licence terms for open weights that restrict commercial use or scale.

## Interview follow-ups

**Q: When does self-hosting beat a managed API?** A: At sustained high utilisation of a model you can run well, when data must stay in your VPC, or when you need serving-level control; the crossover is utilisation arithmetic plus staffing.

**Q: How do you measure vLLM throughput honestly?** A: With production prompt-length mix, at the p95 TTFT and inter-token latency targets, reporting tokens per GPU-hour at realistic utilisation.

**Q: What autoscaling signal for inference?** A: Queue depth, waiting requests, and KV-cache utilisation; CPU is nearly useless, and scale-out must account for weight-loading time.

**Q: How do you handle GPU scarcity?** A: Capacity reservations for the baseline, multi-AZ and multi-instance-type flexibility, spot for batch overflow, and managed API as spillover.

**Q: Hybrid pattern?** A: Self-host the steady baseline, burst to managed API for peaks, behind one gateway with identical request shape and evals on both paths.

## Deep dive — derivations, edge cases and decision rules

### Why context length, not parameter count, sets concurrency

Weights are a fixed tax; the KV cache is the variable that decides how many requests share a GPU. For a decoder with $L$ layers, $H_{kv}$ key-value heads, head dimension $d_h$, and $b$ bytes per stored element, each token occupies

$$
m_{token}=2\,L\,H_{kv}\,d_h\,b
$$

where the factor $2$ covers keys and values. Take a hypothetical 70B-class model with $L=80$, $H_{kv}=8$, $d_h=128$, stored in FP8 so $b=1$: then $m_{token}=163{,}840$ bytes, about $0.164$ MB. A four-GPU tensor-parallel node with $320$ GB aggregate memory, $140$ GB of FP16 weights, and $30$ GB reserved for activations and fragmentation leaves roughly $150$ GB for cache, hence about $915{,}000$ cached tokens. At a mean live context of $6{,}000$ tokens that supports near $152$ concurrent sequences; at $24{,}000$ tokens only $38$. Throughput claims quoted without context length therefore hide a fourfold capacity swing. Prefix caching changes the numerator only for the shared prefix: if $4{,}000$ of $6{,}000$ tokens are a common instruction block stored once, effective private context falls to $2{,}000$ tokens and concurrency roughly triples, provided eviction does not discard the prefix between bursts.

### A second sizing: overnight contract extraction

Suppose a legal-technology team extracts clauses from $60{,}000$ contracts nightly inside an eight-hour window, each producing $700$ output tokens. Required mean output rate is $60{,}000 \times 700 / 28{,}800 \approx 1{,}458$ tokens per second. One measured node sustains $2{,}100$ output tokens per second at the required accuracy and a p95 inter-token latency of $60$ ms, so a single node offers $44\%$ headroom and a second node is bought purely for failure tolerance, not throughput. At a hypothetical USD $11$ per node-hour, two nodes for eight hours cost USD $176$ per night, or USD $0.0029$ per contract before storage and orchestration. Sensitivity: if mean output doubles to $1{,}400$ tokens because clauses need verbatim quotations, required rate becomes $2{,}917$ tokens per second, one node no longer suffices even without redundancy, and the fleet jumps to three nodes for the same resilience, raising nightly compute to USD $264$. If instead input context doubles while output stays fixed, decode rate barely moves but prefill time and cache occupancy rise, so the binding constraint shifts from tokens per second to time-to-first-token and preemption rate. That distinction tells you whether to buy more GPUs or shorten prompts.

### Where the arithmetic breaks

Long-tail prompts poison batching: a few $100$k-token requests can occupy cache that would serve dozens of short ones, so route by predicted context class rather than mixing everything in one pool. Quantisation that halves weight memory may still lose money if accuracy drops force a larger model or human review on $5\%$ more documents. Spot capacity is attractive for the nightly job yet dangerous when a reclaim at hour seven leaves no time to restart a partially processed shard; checkpoint per contract, never per batch. Managed quotas fail differently: a tokens-per-minute ceiling is usually enforced over rolling windows, so a burst at the top of the minute can throttle even when hourly volume looks modest. Finally, tensor parallelism across nodes adds network latency to every layer; a model that fits on one node usually beats a nominally faster sharded layout for interactive traffic.

### Thresholds to apply

- If sustained utilisation at the latency target stays below $30\%$ for four consecutive weeks, then move that workload to a managed endpoint and release the reservation.
- If p95 context exceeds $16$k tokens and cache preemptions exceed $1\%$ of requests, then split long-context traffic onto its own pool before adding GPUs.
- If one node failure would miss a contractual deadline, then provision $N+1$ nodes regardless of average utilisation.
- If prefix-cache hit rate is under $20\%$, then stop crediting prefix caching in capacity plans and remeasure.
- If managed quota headroom at peak is under $2\times$, then buy provisioned throughput or keep a self-hosted spillover path warm.

### Sources

- [Amazon Bedrock Provisioned Throughput](https://docs.aws.amazon.com/bedrock/latest/userguide/prov-thru-use.html)
- [vLLM documentation](https://docs.vllm.ai/en/latest/)

## Cheat sheet

- Cost per 1M tokens = GPU $/hour divided by tokens per GPU-hour at real utilisation.
- Managed wins spiky/low volume; self-hosted wins steady high utilisation.
- Throughput counts only at your latency target and prompt mix.
- Autoscale on queue/KV-cache, pre-warm for weight loading.
- Baseline self-host + managed burst is the common optimum.

## Primary sources


- AWS Documentation, Amazon Bedrock AgentCore overview (Harness, Runtime, Gateway, MCP/A2A): https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/what-is-bedrock-agentcore.html
- AWS Documentation, Agentic AI Lens guardrails/evaluations (Bedrock Guardrails, AgentCore Evaluations/Observability): https://docs.aws.amazon.com/wellarchitected/latest/agentic-ai-lens/agentsec04-bp01.html
- Google Cloud Documentation, Gemini Enterprise Agent Platform name changes (Vertex AI -> Agent Platform, Agent Engine -> Agent Runtime, Vertex AI Search -> Agent Search, Vector Search 2.0 -> Agent Retrieval): https://cloud.google.com/gemini-enterprise-agent-platform/vertex-ai-name-changes
- Google Cloud Documentation, Configure Model Armor on a gateway (Agent Gateway guardrails): https://cloud.google.com/gemini-enterprise-agent-platform/govern/configure-model-armor
- Microsoft Learn, Microsoft Foundry capability reference (models, agents, observability, guardrails): https://learn.microsoft.com/en-us/azure/foundry/concepts/capability-reference
- Microsoft Learn, What is Foundry IQ? (Azure AI Search is now Foundry IQ; agentic retrieval): https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/what-is-foundry-iq
- Model Context Protocol, Architecture overview (host/client/server, `server/discover`, deprecations): https://modelcontextprotocol.io/docs/draft/learn/architecture
- Model Context Protocol Blog, The 2026-07-28 Specification (stateless core, MRTR, Tasks extension, CIMD/DCR, deprecations): https://blog.modelcontextprotocol.io/posts/2026-07-28/
- Agent2Agent Protocol Specification (latest released 1.0.0; Agent Card, operations, bindings, task states): https://a2a-protocol.org/dev/specification/
- Agent2Agent Protocol Specification 0.3.0 (legacy method/state names, for migration contrast): https://a2a-protocol.org/v0.3.0/specification/

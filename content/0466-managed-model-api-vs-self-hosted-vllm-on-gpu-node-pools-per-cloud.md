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

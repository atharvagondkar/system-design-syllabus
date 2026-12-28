---
title: Case: design a multi-cloud AI platform with per-cloud model access
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 464
---

## Definition

**Prompt:** Design an AI platform used by product teams in several countries. It must offer model access from more than one cloud, keep customer data in its home region, survive the loss of one provider's model endpoint, and give finance a per-team bill. **Objective:** a single internal API for chat, embeddings, and agents, with routing, policy, and observability centralised, while data and inference stay inside each cloud boundary. **Constraints:** no prompt or document content may cross cloud or regional boundaries; latency overhead from the platform layer must stay under 50 ms p95 excluding model time; teams onboard self-service; the platform team is small, so managed services are preferred per cloud.

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           | design a multi-cloud AI platform with  |
           |         per-cloud model access         |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Clarifying questions

- Which workloads: interactive chat, batch summarisation, embeddings for search, agents with tools? Each has different latency and quota profiles.
- What data classes flow through prompts, and which regions are permitted per class?
- Is provider failover allowed to change model quality silently, or must degraded mode be explicit?
- What are peak tokens per minute per region, and which models are approved for which data class?
- Who owns evals and prompt changes: platform or product teams?

## Structure

Separate the control plane from the data plane. The control plane, run once, holds the model registry, routing policy, quotas, API keys, and cost allocation. The data plane is deployed per cloud and region: a gateway that authenticates, enforces policy, routes to that cloud's model endpoints (Bedrock on AWS, Gemini on GCP, Foundry models on Azure), redacts and logs metadata, and emits traces. Prompts never leave the region; only metadata, token counts, latency, model name, team, crosses to central billing and dashboards. Each regional gateway is stateless behind a load balancer; configuration is pushed from the control plane as versioned bundles so a control-plane outage does not stop inference.

## Quantified model solution

Hypothetical sizing: 40 product teams, peak 3,000 requests per second globally across six regions, average 1,500 input and 400 output tokens. That is 4.5M input tokens per second at peak in aggregate, but quotas bind per region and per model, so capacity planning is per-region: the largest region at 900 rps needs 1.35M input tokens per second, roughly 81M tokens per minute, far above default quotas, which forces early quota requests and multi-model routing. Gateway overhead budget: auth and policy checks cached locally at 5 ms, routing decision 2 ms, logging asynchronous, so p95 added latency stays near 10-20 ms.

Routing policy per request: data class and region filter the candidate model set; among candidates, route by health, quota headroom, cost, and quality tier. Interactive traffic prefers the primary model; on throttling or 5xx, fail over to a second model in the same region, then to the same model in a paired region only if the data class permits. Circuit breakers per endpoint prevent retry storms; retries are allowed once, only before first token, because retrying a streamed response duplicates output. Cost allocation: every request carries team and feature tags; token counts from provider responses are priced from a versioned price table into a per-team ledger, reconciled monthly against provider bills.

Evals and guardrails sit in the gateway path per region: input filters for PII and injection patterns, output filters where required, and asynchronous sampling of traces into the eval pipeline. Prompt and model versions are pinned per team with canary rollout, because a silent model upgrade is a behaviour change.

## Alternates: when each wins

**Alternate A, single cloud with multi-region:** simpler identity, quotas, and billing; wins unless regulation, customer placement, or model availability genuinely requires a second provider. Most companies should start here and keep the gateway abstraction as the exit ramp.

**Alternate B, fully decentralised per-cloud platforms:** each cloud has its own gateway, registry, and policy with only reporting centralised. Wins when regions must operate autonomously for long periods or organisational ownership is split by cloud; loses on consistency of policy and duplicated platform work.

The model solution, central control plane with regional data planes, wins when policy consistency and one developer experience matter but data cannot move.

## Scaling

Scale the gateway horizontally per region; it is stateless and CPU-light compared with model latency. The binding constraints are provider quotas, so maintain a quota ledger per region/model with headroom alerts and pre-negotiated increases ahead of launches. Add regions by deploying the same gateway bundle and registering endpoints. Batch workloads go through a separate queue-backed path with lower priority and cheaper models, protecting interactive quota. Cache embeddings and, where semantics allow, prompt prefixes; semantic caching only for approved low-risk use cases.

## AWS / GCP / Azure mapping

AWS: API Gateway or ALB plus containerised gateway on ECS/EKS, Bedrock model endpoints, PrivateLink, CloudWatch and X-Ray via OpenTelemetry. GCP: Cloud Load Balancing plus Cloud Run/GKE gateway, Gemini via Gemini Enterprise Agent Platform (formerly Vertex AI), VPC Service Controls for data perimeter. Azure: APIM or Container Apps gateway, Microsoft Foundry models, Private Link. Identity federates from one IdP into each cloud; secrets live in each cloud's manager; traces export in OpenTelemetry format to one backend with content redacted.

## Traps

- Centralising prompts for logging and accidentally creating a cross-region data lake of customer content.
- Failover that silently downgrades model quality for a regulated use case.
- Retrying after streaming has begun, duplicating tokens and corrupting client state.
- Quota planning in aggregate while limits bind per region and model.
- One global API key per team with no per-feature attribution, making cost allocation fiction.
- Control plane in the request path, so its outage becomes an inference outage.

## Interview follow-ups

**Q: How do you fail over between providers if data cannot cross regions?** A: Fail over within the region to another model or provider endpoint deployed there; cross-region only for data classes that permit it, and mark degraded mode in response metadata.

**Q: How do you keep gateway latency under 50 ms?** A: Local cached auth and policy, in-memory routing tables, asynchronous logging, and no synchronous calls to the control plane.

**Q: How is cost allocated fairly?** A: Tag every request with team and feature, price actual token counts from a versioned table, and reconcile against provider invoices monthly.

**Q: What happens when a provider throttles?** A: Circuit breaker opens, traffic shifts to the secondary model, batch traffic is shed first, and quota headroom alerts fire before hard limits.

**Q: How do teams pin model behaviour?** A: Versioned model and prompt pins per team, canary rollout with eval gates, and explicit opt-in to upgrades.

## Rubric

Strong answers separate control and data planes, keep content regional, size quotas per region/model, handle streaming retry semantics, and price the platform tax. Weak answers draw one global gateway, ignore data residency, or treat multi-cloud as free redundancy.

## 60-90 second closing

One API for teams, many endpoints underneath: a central control plane owns registry, policy, and billing, while regional gateways in each cloud enforce data residency and route to local model endpoints with health- and quota-aware failover. Content never crosses boundaries, only metadata does. The design pays a duplicated data plane to buy placement choice and provider resilience, and it scales by adding regions and quota, not by redesigning the platform.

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

## Deep dive — derivations, edge cases and decision rules

### Quota arithmetic binds per model, and retries multiply it

The platform's real capacity in a region is set by the tightest of several ceilings. For model $m$ with token quota $Q_m$ tokens per minute, mean total tokens per request $\bar{t}$, and retry amplification factor $a \ge 1$ (extra attempts from throttling, timeouts and client retries), sustainable request rate is

$$R_m = \frac{Q_m}{60 \, \bar{t} \, a}, \qquad R_{\text{region}} = \sum_m R_m \ \text{only if routing can split freely}$$

The summation caveat matters: quality tiers, data-class restrictions and pinned models fragment the pool, so effective capacity is the sum over permitted subsets, often far below the headline total. Retry amplification is the feedback loop to fear — as utilisation approaches quota, throttling rises, clients retry, $a$ grows, and effective capacity shrinks precisely under load, a congestion collapse familiar from telephony. Gateway overhead has a similar budget derivation: with auth cache hit ratio $h$, cached check cost $c_1$ and uncached identity call $c_2$, mean auth latency is $h c_1 + (1-h) c_2$, but p95 is governed by the miss path whenever $1-h > 5\%$, so cache hit ratio must exceed $95\%$ before the fast path even appears in p95.

### Second example: a bank's internal assistant across two clouds

Hypothetical: a bank deploys the platform in two regions on different clouds, each capped by a primary model quota of $2.0$ million tokens per minute, mean request size $\bar{t} = 1{,}900$ tokens, forecast peak $240$ rps per region. One model sustains $2.0\text{M}/(60 \times 1{,}900) \approx 17.5$ rps — an order of magnitude short, forcing a portfolio: primary model for complex queries ($15\%$ of traffic), a smaller model with $8$ million TPM for routine work ($70\%$), and batch summarisation deferred off-peak ($15\%$). Routine tier capacity is $8\text{M}/(60 \times 1{,}200) \approx 111$ rps against demand $0.70 \times 240 = 168$ rps, still short; prompt trimming that cuts $\bar{t}$ from $1{,}200$ to $800$ tokens raises capacity to $167$ rps, and semantic caching of policy-question repeats at $12\%$ hit rate closes the rest. Sensitivity: if retry amplification rises from $1.05$ to $1.6$ during a throttling episode, routine capacity falls from $167$ to about $110$ rps, so the gateway must enforce retry budgets and shed batch first. If mean output length doubles because a prompt change encourages verbosity, $\bar{t}$ growth alone can halve headroom without any traffic increase — token telemetry per prompt version is therefore a capacity signal.

### Case-specific edge cases

Failover to a model with a smaller context window truncates long conversations mid-session. Guardrail filters differ per cloud, so the same prompt is blocked in one region and answered in another, confusing users and auditors. Embedding model changes during failover corrupt vector-space comparability for search. Per-team quotas without per-feature attribution let one runaway agent loop starve a team's interactive traffic. Cost ledgers priced from list tables drift from invoices when committed-use discounts apply unevenly. Control-plane bundles pushed without version pinning let regions run different routing policy during a rollout, complicating incident analysis.

### Decision rules

- If forecast peak exceeds $70\%$ of $\sum R_m$ over permitted models, then request quota increases or add a model tier before launch.
- If retry amplification $a$ exceeds $1.2$ sustained, then enforce gateway retry budgets and circuit breakers before adding capacity.
- If auth cache hit ratio is below $95\%$, then p95 overhead targets are unachievable; fix caching before optimising code.
- If a failover target lacks equal context window or guardrail behaviour, then mark degraded mode in response metadata and exclude regulated tiers.
- If one team's agent traffic exceeds its interactive traffic, then split quotas by feature class with separate circuit breakers.

### Sources

- [Amazon Bedrock quotas documentation](https://docs.aws.amazon.com/bedrock/latest/userguide/quotas.html)
- [Microsoft Foundry Azure OpenAI quotas and limits](https://learn.microsoft.com/en-us/azure/foundry/openai/quotas-limits)

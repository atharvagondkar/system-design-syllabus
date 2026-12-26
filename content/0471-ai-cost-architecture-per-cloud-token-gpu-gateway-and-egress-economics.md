---
title: AI cost architecture per cloud: token, GPU, gateway and egress economics
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 471
---

## Definition

AI cost architecture is the design of where money goes in an AI system and how unit economics stay controlled as usage grows: token costs for managed models, GPU fleet costs for self-hosted inference, gateway and platform overhead, data movement and egress, and the supporting costs of evals, logging, and storage. Per cloud the levers differ in name, provisioned throughput and batch discounts on AWS Bedrock, committed use and batch prediction on GCP, provisioned throughput units in Azure Foundry, but the structure is constant: cost per successful task, not cost per token, is the number that matters.

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           |     token, GPU, gateway and egress     |
           |               economics                |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

Token price is the sticker; cost per task is the bill. An agent that retries, re-reads long context every step, and calls a frontier model for trivial classification can cost ten times a designed pipeline answering the same request. Conversely, a cheaper model that fails and escalates to a human is the most expensive option of all. Cost architecture means routing each subtask to the cheapest capability that meets its quality bar, caching what repeats, and measuring cost against outcomes.

## How it works / Formal theory

Build the unit-cost model before optimising:

```text
cost_per_task = sum over steps (input_tokens x p_in + output_tokens x p_out)
              + tool/infra cost + eval/logging amortised + human_escalation_rate x human_cost
effective_cost = cost_per_task / success_rate
```

Levers, roughly in order of impact: model routing and cascading, small model first with escalation on low confidence; context discipline, trimming history, summarising, and retrieving fewer, better chunks; prompt caching for shared system prompts and few-shot blocks, often billed at a steep discount on cached input; batch APIs for offline work at roughly half price; output length control, since output tokens usually price several times input; self-hosting steady baselines where utilisation justifies it; and egress awareness when models, data, and users sit in different clouds or regions.

Gateway economics: the gateway itself is cheap compute, but it is where budgets, quotas per team, model allow-lists, and cost attribution are enforced. FinOps practice: tag every request with team and feature, alert on cost-per-task anomalies rather than total spend, set per-team monthly budgets with soft and hard caps, and review the top cost drivers weekly during growth phases. Commitments, provisioned throughput or GPU reservations, convert variable cost to fixed at a discount; size them to the confident baseline, never the forecast peak.

## Worked example

Hypothetical: a document-processing pipeline handles 1M documents monthly. Frontier model on every document at 4,000 input and 500 output tokens, priced hypothetically at $3/$15 per million tokens, costs 1M x (0.004 x 3 + 0.0005 x 15) = about $19,500 monthly. Redesign: a small model classifies and extracts for 85% of documents at one tenth the price, escalating 15% to the frontier model; prompt caching cuts repeated instruction tokens; batch processing removes the real-time premium. New cost is roughly $3,500-4,500 monthly at equal measured accuracy on the eval set. The saving came from routing and caching, not from negotiating token price.

## Comparisons & trade-offs

| Lever | Typical saving | Risk |
|---|---|---|
| Model routing/cascade | 50-90% on routed traffic | Quality drop if escalation threshold is wrong |
| Prompt caching | Large on shared-prefix workloads | Cache invalidation and privacy scoping |
| Batch APIs | About 50% vs real-time | Latency hours, not seconds |
| Context trimming/RAG precision | Proportional to tokens removed | Missing needed evidence |
| Self-hosted baseline | Wins above utilisation crossover | Fleet operations, GPU scarcity |
| Provisioned throughput/commitments | Discount vs on-demand | Paying for unused capacity |
| Output length control | Direct, output tokens are dearest | Truncated or terse answers |

Every lever trades against quality or latency; eval gates decide whether the trade is real.

## Failure modes & traps

- Optimising cost per token while cost per successful task rises through failures and retries.
- Agent loops with unbounded steps and full-history context re-sent each iteration, quadratic token growth.
- Cross-cloud architecture where egress on documents and embeddings exceeds model savings.
- Commitments sized to peak forecast, converting a growth miss into a fixed-cost problem.
- No per-team attribution, so one team's experiment becomes everyone's bill shock.
- Caching responses across users or data classes, leaking content for a saving.

## Interview follow-ups

**Q: What is the right cost metric?** A: Cost per successful task, including retries, evals, and human escalation, divided by success rate; token price alone misleads.

**Q: Biggest cost levers in order?** A: Routing to smaller models, context discipline, prompt caching, batch for offline, output control, then commitments and self-hosting baselines.

**Q: How do you enforce budgets?** A: Gateway-level per-team quotas and caps, request tagging for attribution, anomaly alerts on cost per task, and model allow-lists per use case.

**Q: When do commitments make sense?** A: For the confident baseline of steady traffic; size to the floor you would bet on, keep peaks on-demand.

**Q: Where does egress hide in AI systems?** A: Cross-region document and embedding movement, multi-cloud model calls, and log/trace export; price bytes in the architecture.

## Cheat sheet

- Optimise cost per successful task, not per token.
- Route small-first, cache shared prefixes, batch the offline work.
- Output tokens cost most; control length and retries.
- Commit to the baseline floor, never the forecast peak.
- Attribute every request to team/feature at the gateway.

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

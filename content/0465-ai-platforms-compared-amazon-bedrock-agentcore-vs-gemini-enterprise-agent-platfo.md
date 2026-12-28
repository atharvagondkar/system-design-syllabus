---
title: AI platforms compared: Amazon Bedrock + AgentCore vs Gemini Enterprise Agent Platform vs Microsoft Foundry
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 465
---

## Definition

The three hyperscalers now sell a full agent platform, not just model APIs. Amazon Bedrock provides managed foundation models and knowledge bases; Amazon Bedrock AgentCore adds agent runtime, memory, identity, gateway, and observability components. Google's Gemini Enterprise Agent Platform, built on Vertex AI, combines Gemini models with Agent Runtime (formerly Vertex AI Agent Engine), agent development tooling, and enterprise search and grounding. Microsoft Foundry, the evolution of Azure AI Foundry, unifies model catalogue, agent service, evaluations, and governance under Azure identity and policy. Comparing them means comparing the whole stack: models, runtime, tools, memory, evals, identity, networking, and how much of your architecture each one wants to own.

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           |  Amazon Bedrock + AgentCore vs Gemini  |
           | Enterprise Agent Platform vs Microsoft |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

Choosing an AI platform is choosing where your agents live, whose identity system they use, and which console your security team audits. Model quality differences narrow and leapfrog quarterly; platform gravity, data residency, VPC integration, audit logging, and procurement terms, persists for years. The practical question is rarely "which platform is best" and usually "which platform fits the cloud where our data and identity already are, and what do we keep portable in case that changes."

## How it works / Formal theory

Evaluate in layers, scoring each against your constraints rather than vendor demos:

```text
platform_fit = model_access + runtime_fit + data_residency + identity_integration
             + eval_observability + networking + commercial_terms - lock_in_cost
```

Model layer: first-party models (Amazon Nova and partner models on Bedrock, Gemini on Google, OpenAI and partner models in Foundry) plus catalogue breadth and regional availability. Runtime layer: how agent code executes, session and memory handling, tool invocation, and whether you can bring your own container or framework. Knowledge layer: managed RAG and grounding services and their connectors to enterprise data. Governance layer: guardrails, content filters, eval tooling, audit trails, and policy integration with the cloud's IAM. Commercial layer: token pricing, provisioned throughput options, commitment discounts, and data-use terms, especially whether prompts train provider models.

Portability strategy: keep prompts, eval datasets, and tool definitions in your own repository in open formats; put a thin internal gateway in front of model calls; use OpenTelemetry for traces. Accept lock-in where the managed service is the point, such as identity-integrated grounding, and avoid it where it is incidental, such as storing eval history only in a vendor console.

## Worked example

Hypothetical: a company already on AWS with customer data in S3 and identity in IAM evaluates all three. Bedrock plus AgentCore wins on data gravity: knowledge bases read S3 directly, AgentCore identity integrates with IAM, and PrivateLink keeps traffic off the internet. Gemini's models score slightly higher on the company's eval set, so the platform gateway routes one non-sensitive summarisation workload to Gemini while regulated workloads stay on Bedrock. Foundry is not adopted because the company has no Azure estate and a third identity system would cost more than any model delta. The decision is recorded with the eval numbers and a review date, because model rankings will change before the platform commitment does.

## Comparisons & trade-offs

| Dimension | Bedrock + AgentCore | Gemini Enterprise Agent Platform | Microsoft Foundry |
|---|---|---|---|
| Model strength | Partner breadth, Claude/Nova access | Gemini first-party, multimodal | OpenAI models plus catalogue |
| Agent runtime | AgentCore Runtime/Harness, framework-agnostic | Agent Runtime (formerly Agent Engine), ADK-oriented | Foundry Agent Service |
| Data grounding | Knowledge Bases over S3 and sources | Enterprise search, Agent Search (formerly Vertex AI Search) | Foundry IQ (Azure AI Search) |
| Identity and policy | IAM, VPC, PrivateLink | Google IAM, VPC Service Controls | Entra ID, Azure Policy, Private Link |
| Ecosystem pull | AWS estate | Google Workspace/data estate | Microsoft 365 and Azure estate |

Verify current product names and regional availability before committing; this layer of the market renames and repackages frequently, and features arrive region by region.

## Failure modes & traps

- Selecting on a benchmark while ignoring that the winning model is unavailable in your required region or data-residency boundary.
- Storing prompts, evals, and traces only inside the vendor console, making exit an archaeology project.
- Assuming guardrails and content filters behave identically across platforms; each has different categories, thresholds, and false-positive profiles.
- Discovering late that provisioned throughput or quota for the chosen model cannot meet launch demand.
- Letting each team pick a different platform, tripling identity, audit, and on-call surface.
- Data-use terms unread: retention, human review, and training-use clauses differ by service and tier.

## Interview follow-ups

**Q: How do you compare the three platforms?** A: Layer by layer, models, runtime, grounding, identity, evals, networking, commercials, scored against data residency and existing estate, not demo quality.

**Q: What usually decides it?** A: Where data and identity already live. Model deltas are temporary; platform gravity is durable.

**Q: How do you limit lock-in?** A: Own prompts, evals, and tool schemas; gateway in front of model calls; OpenTelemetry traces; accept lock-in only where managed integration is the value.

**Q: When would you run two platforms?** A: A specific model or grounding capability wins on evals for a bounded workload, routed through the gateway, while the primary platform hosts the rest.

**Q: What must legal verify?** A: Data retention, training use, subprocessors, regional processing, and audit log availability for the exact service tier.

## Deep dive — derivations, edge cases and decision rules

### Total platform cost is tokens plus gravity

Compare platforms on annualised total cost, not token list price. For workload volume $V$ tokens per year at blended price $p$, plus data-movement cost $G$ (egress, replication, re-ingestion of grounding corpora), integration and identity work $I$ amortised over the commitment, and expected exit cost $p_e E$:

$$C_{\text{platform}} = V p + G + \frac{I}{H} + p_e E$$

Token price dominates only at high $V$; for many enterprise agent workloads $V p$ is surprisingly small next to $G$ and $I$, which is the quantitative form of "data gravity decides". Quality enters through task success rate $s$: cost per successful task is $C/(N s)$ for $N$ tasks, so a model $20\%$ dearer per token that lifts success from $0.78$ to $0.86$ is still dearer per outcome, because $1.2/0.86 \approx 1.395$ exceeds $1/0.78 \approx 1.282$; it would need success near $0.94$ to break even, which is why the division must be done rather than gestured at. Provisioned throughput changes the shape again: it converts variable token cost into a fixed floor, worthwhile only above a utilisation threshold exactly analogous to compute commitments, with the added risk that model generations turn over faster than commitment terms.

### Second example: a manufacturer scoring three platforms for support agents

Hypothetical: a manufacturer runs $N = 2.4$ million support-agent tasks yearly, averaging $3{,}100$ tokens each, so $V \approx 7.44$ billion tokens. Platform A (incumbent cloud, data already resident): blended $p = $ USD 4.10 per million tokens, $V p \approx $ USD 30.5k, $G \approx $ USD 4k, $I/H = $ USD 60k, success $s = 0.81$. Platform B (rival cloud, better evals): $p = $ USD 3.60, $V p \approx $ USD 26.8k, but grounding corpus replication and egress $G = $ USD 38k, dual identity integration $I/H = $ USD 140k, $s = 0.85$. Cost per successful task: A totals USD 94.5k over $1.944$M successes $\approx$ USD 0.0486; B totals USD 204.8k over $2.04$M $\approx$ USD 0.1004 — the "better, cheaper model" costs double per outcome once gravity is priced. Sensitivity: if volume grows tenfold, $V p$ becomes USD 305k versus USD 268k and B's token advantage (USD 37k) still does not cover its USD 114k gravity penalty; B wins only if success gap widens to roughly $s_B = 0.93$ at current volume, or if the corpus moves to B for other reasons, collapsing $G$ and $I$. Platform C, in the Microsoft estate the firm lacks, is excluded on identity cost before scoring begins.

### Comparison traps

Benchmark scores quoted by vendors use their prompts, their guardrail settings and their region; your eval set in your residency boundary is the only comparable number. Agent runtime features demo well but may not support your framework version, VPC topology or audit-log retention. Memory and session services store conversation data whose retention and deletion semantics need legal review per platform. Tool-calling and structured-output reliability differ more between models than headline reasoning scores suggest. Regional availability of a named model lags announcements by months. Commitment discounts tied to a platform's token spend can strand budget if a better model appears elsewhere mid-term.

### Decision rules

- If $G + I/H$ exceeds $V p$ for a challenger platform, then token-price comparisons are irrelevant; decide on gravity and success rate.
- If cost per successful task differs by under $10\%$ between platforms, then choose the incumbent-cloud option and spend effort on evals.
- If provisioned throughput utilisation would sit below $60\%$ at forecast volume, then stay on-demand regardless of discount headline.
- If prompts, evals or traces cannot be exported in open formats, then add a full rebuild estimate to $E$ before signing.
- If the winning model is unavailable in a required region, then it scores zero for that workload, not "coming soon".

### Sources

- [Amazon Bedrock AgentCore overview](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/what-is-bedrock-agentcore.html)
- [Microsoft Foundry capability reference](https://learn.microsoft.com/en-us/azure/foundry/concepts/capability-reference)

## Cheat sheet

- Bedrock+AgentCore: AWS gravity, partner models. Gemini platform: first-party models, Google data. Foundry: OpenAI access, Microsoft estate.
- Score layers, not demos; region and residency first.
- Own prompts/evals/tools; gateway model calls; OTel traces.
- Check quota and provisioned throughput before launch commitments.
- Re-verify names, regions, and terms; this market repackages often.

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

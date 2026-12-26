---
title: Eval, observability and guardrails wiring per cloud AI platform
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 470
---

## Definition

Eval, observability, and guardrails wiring is the production feedback system around an AI feature: traces that record each model, tool, and retrieval step; evaluations that score quality offline and online; and guardrails that filter inputs and outputs for safety, PII, and policy. Per cloud, the managed pieces include Bedrock Guardrails and model evaluation, Gemini Enterprise Agent Platform evaluation and Model Armor on GCP, and Foundry evaluations/guardrails (Content Safety) on Azure; the portable layer is OpenTelemetry instrumentation with GenAI semantic conventions exporting to your own backend.

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           |   Eval, observability and guardrails   |
           |      wiring per cloud AI platform      |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

A traditional service fails loudly with 500s; an AI feature fails fluently with a confident wrong answer and a 200 status. Wiring exists to make quality observable: every response traceable to its prompt version, model version, retrieved chunks, and tool calls, and every change gated by measured quality rather than demo impressions. Guardrails are the runtime half, evals are the learning half, and traces are the evidence connecting them.

## How it works / Formal theory

Instrument the request path with spans: gateway, retrieval, rerank, model call, tool calls, guardrail checks. Attach attributes: prompt template version, model identifier, token counts, latency per span, cost estimate, user cohort, and eval scores when computed. Sample intelligently: keep all traces with errors, guardrail hits, or negative feedback; sample routine successes at a rate that bounds storage.

Eval design has three loops:

```text
offline: golden dataset scored in CI on prompt/model/harness change; gate merge
online:  sampled production traces scored by judges and heuristics; alert on drift
human:   annotation queue for disagreements, new failure classes, judge calibration
quality_slo = e.g. groundedness >= 0.92, refusal precision >= 0.98, p95 latency <= 4s
```

Guardrails layer: input checks for injection patterns, PII detection and redaction, topic and policy filters; output checks for groundedness against retrieved sources, PII leakage, format and schema validation, and tool-call argument validation before execution. Each guardrail decision is logged with its category and score so false positives are tunable. Judge models need calibration against human labels and bias checks, position and verbosity bias are documented failure modes, and judge cost must be budgeted as a fraction of serving cost.

Per cloud, managed guardrails integrate with the model endpoint and identity; self-hosted or third-party filters sit in the gateway. Either way, policy definitions and eval datasets should live in your repository, versioned, not only in a console.

## Worked example

Hypothetical: a support assistant ships a prompt change. CI runs 800 golden cases: groundedness rises 0.91 to 0.93, but refusal precision drops because the new prompt refuses billing questions it should answer. The gate blocks merge until a routing fix restores refusal precision. In production, 2% of traces are judge-scored hourly; a drift alert fires when groundedness drops 3 points after a provider model update, and the version attribution in traces identifies the new model build as the cause. Guardrail logs show PII redaction false positives on order numbers, so the pattern is tuned. Each loop catches a different failure class; none is redundant.

## Comparisons & trade-offs

| Layer | AWS | GCP | Azure | Portable option |
|---|---|---|---|---|
| Guardrails | Bedrock Guardrails | Model Armor | Content Safety | Gateway filters, open models |
| Evals | Bedrock / AgentCore evaluations | Agent Platform evaluation | Foundry evaluations | Own harness + judge models |
| Tracing | CloudWatch/X-Ray | Cloud Trace/Logging | Azure Monitor | OpenTelemetry GenAI conventions |
| Feedback | Application logs | BigQuery analysis | App Insights | Own warehouse and annotation tool |

Managed wiring is fastest inside one cloud; OpenTelemetry plus owned eval datasets keeps the evidence portable when models or clouds change.

## Failure modes & traps

- Traces that log full prompts with PII into a broadly accessible backend, creating a compliance incident.
- Eval set that mirrors the demo questions, so gates pass while real user phrasing fails.
- Judge model from the same family as the generator, sharing blind spots and inflating scores.
- Guardrails tuned only for false negatives; false-positive refusals quietly destroy task completion.
- No version attribution, so a quality drop cannot be tied to prompt, model, or index change.
- Sampling that drops exactly the rare failure traces needed for debugging.

## Interview follow-ups

**Q: What are the three eval loops?** A: Offline golden sets gating changes in CI, online judge scoring of sampled production traces for drift, and human annotation for calibration and new failure classes.

**Q: What goes in a trace?** A: Spans for retrieval, model, tools, and guardrails, with prompt/model versions, tokens, latency, cost, and scores; content redacted per data policy.

**Q: How do you calibrate an LLM judge?** A: Compare against human-labelled sets, measure agreement per category, check position/verbosity bias, and re-calibrate on model or rubric change.

**Q: Guardrail false positives: why care?** A: Over-refusal is a quality failure users feel immediately; log every decision with category and score so thresholds are tunable with data.

**Q: Managed guardrails or gateway filters?** A: Managed for endpoint integration and maintained categories; gateway filters when policy must be identical across clouds or models.

## Cheat sheet

- Traces with version attribution are the evidence layer; OTel GenAI conventions.
- Offline gates, online drift scoring, human calibration: three loops.
- Keep all error/guardrail/feedback traces; sample routine successes.
- Log guardrail decisions with scores; tune false positives too.
- Own eval datasets and policy definitions in version control.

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

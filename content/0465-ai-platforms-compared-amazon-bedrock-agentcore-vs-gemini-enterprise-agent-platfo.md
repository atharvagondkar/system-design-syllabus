---
title: AI platforms compared: Amazon Bedrock + AgentCore vs Gemini Enterprise Agent Platform vs Microsoft Foundry
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 465
---
# AI platforms compared: Amazon Bedrock + AgentCore vs Gemini Enterprise Agent Platform vs Microsoft Foundry

> 18.7 Deploying LLM & agent systems per cloud · Priority P0

## Why this matters

AI platforms compared: Amazon Bedrock + AgentCore vs Gemini Enterprise Agent Platform vs Microsoft Foundry is a load-bearing topic: interviewers probe it because it separates memorised vocabulary from judgement about a real architecture decision. A strong answer connects the concept to scale, consistency, availability, cost and operability — in that order — and states the trade-off explicitly instead of listing features.

## Core intuition

Model catalogues, agent runtimes, memory, gateway/tooling, evals/observability and governance per platform, using current names: Vertex AI evolved into Gemini Enterprise Agent Platform (Agent Engine → Agent Runtime); Azure AI Foundry became Microsoft Foundry. Follow-ups: pick per constraint (estate, models, residency) and name the lock-in points. Sources: AWS AgentCore docs, checked 2026-12-26, https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/what-is-bedrock-agentcore.html · Google Cloud name-changes doc, https://cloud.google.com/gemini-enterprise-agent-platform/vertex-ai-name-changes · Microsoft Learn, 'What is Microsoft Foundry?', https://learn.microsoft.com/en-us/azure/foundry/what-is-foundry

Think of it as a contract: inputs you control, outputs you promise, and the conditions under which the promise fails. If you cannot state all three, you do not yet own the topic.

## Deep dive

- **Model catalogues** — define it precisely, state when it applies, and name the failure mode when it is ignored.
- **Agent runtimes** — define it precisely, state when it applies, and name the failure mode when it is ignored.
- **Gateway/tooling** — define it precisely, state when it applies, and name the failure mode when it is ignored.
- **Evals/observability and governance per platform, using current names** — define it precisely, state when it applies, and name the failure mode when it is ignored.
- **Vertex AI evolved into Gemini Enterprise Agent Platform (Agent Engine → Agent Runtime)** — define it precisely, state when it applies, and name the failure mode when it is ignored.
- **Azure AI Foundry became Microsoft Foundry. Follow-ups** — define it precisely, state when it applies, and name the failure mode when it is ignored.
- **Pick per constraint (estate** — define it precisely, state when it applies, and name the failure mode when it is ignored.
- **Models, residency) and name the lock-in points. Sources** — define it precisely, state when it applies, and name the failure mode when it is ignored.
- **AWS AgentCore docs, checked 2026-12-26, https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/what-is-bedrock-agentcore.html · Google Cloud name-changes doc, https://cloud.google.com/gemini-enterprise-agent-platform/vertex-ai-name-changes · Microsoft Learn, 'What is Microsoft Foundry?', https://learn.microsoft.com/en-us/azure/foundry/what-is-foundry** — define it precisely, state when it applies, and name the failure mode when it is ignored.

## How to reason about it in an interview

1. **Clarify** — scope, users, scale, and the metric that defines success.
2. **Structure** — break AI platforms compared: Amazon Bedrock + AgentCore vs Gemini Enterprise Agent Platform vs Microsoft Foundry into components or decision points before solving any of them.
3. **Quantify** — put rough numbers on scale, consistency, availability, cost and operability; labelled hypothetical numbers beat hand-waving.
4. **Decide** — pick an option, name what you are giving up, and state the evidence that would flip you.
5. **Guardrail** — failure modes, monitoring, rollback, and the human in the loop where one is needed.

## Worked example (hypothetical)

Suppose a team must apply AI platforms compared: Amazon Bedrock + AgentCore vs Gemini Enterprise Agent Platform vs Microsoft Foundry under a fixed deadline with imperfect data. The winning move is rarely the most sophisticated option: it is the simplest version that (a) is measurable within one release cycle, (b) fails safely, and (c) leaves an upgrade path. State the baseline, the expected delta on the primary metric, the cost per unit of improvement, and the kill criterion before building. Numbers in an interview answer should be labelled as assumptions and sensitivity-checked: "if adoption is half my estimate, the decision still holds because...".

## Follow-up questions to expect

- How would you measure whether AI platforms compared: Amazon Bedrock + AgentCore vs Gemini Enterprise Agent Platform vs Microsoft Foundry is working, and what is your guardrail metric?
- What breaks first at 10x scale, and what do you change then?
- What is the cheapest experiment that could prove your approach wrong?
- Where does a human need to stay in the loop, and what does that cost?
- How does this differ across AWS, Google Cloud and Azure if you had to deploy it tomorrow?

## Common traps

- Naming tools or frameworks instead of explaining the mechanism.
- Optimising one axis (scale) while silently wrecking another.
- No baseline: claiming improvement without stating "compared to what".
- Treating a demo result as production evidence; no eval, no monitoring, no rollback.

## Cheat sheet

| Question | One-line answer shape |
| --- | --- |
| What is it? | Problem, mechanism, boundary — in that order |
| Why now? | The metric or risk that changed |
| How measured? | Primary metric + guardrail + eval method |
| What breaks? | First failure at scale + mitigation |
| Trade-off? | What you gave up, and the flip condition |

## Mastery check

- Explain AI platforms compared: Amazon Bedrock + AgentCore vs Gemini Enterprise Agent Platform vs Microsoft Foundry in 60 seconds without jargon, then again in 3 minutes with depth.
- Give one example where it is the wrong choice, and say what you would do instead.
- Sketch the measurement plan: metric, baseline, target, guardrail, review cadence.

---
title: Agent runtime choices per cloud: AgentCore Runtime/Harness vs Agent Runtime vs Foundry Agents vs own containers
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 467
---
# Agent runtime choices per cloud: AgentCore Runtime/Harness vs Agent Runtime vs Foundry Agents vs own containers

> 18.7 Deploying LLM & agent systems per cloud · Priority P1

## Why this matters

Agent runtime choices per cloud: AgentCore Runtime/Harness vs Agent Runtime vs Foundry Agents vs own containers is a load-bearing topic: interviewers probe it because it separates memorised vocabulary from judgement about a real architecture decision. A strong answer connects the concept to scale, consistency, availability, cost and operability — in that order — and states the trade-off explicitly instead of listing features.

## Core intuition

Managed agent loops vs bring-your-own framework in containers; session isolation (microVMs), memory, browser/code-interpreter tools, MCP/A2A support. Follow-ups: long-running agents, human approvals, and runtime lock-in escape. Source: AWS AgentCore docs, checked 2026-12-26, https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/what-is-bedrock-agentcore.html

Think of it as a contract: inputs you control, outputs you promise, and the conditions under which the promise fails. If you cannot state all three, you do not yet own the topic.

## Deep dive

- **Managed agent loops vs bring-your-own framework in containers** — define it precisely, state when it applies, and name the failure mode when it is ignored.
- **Session isolation (microVMs)** — define it precisely, state when it applies, and name the failure mode when it is ignored.
- **Browser/code-interpreter tools, MCP/A2A support. Follow-ups** — define it precisely, state when it applies, and name the failure mode when it is ignored.
- **Long-running agents** — define it precisely, state when it applies, and name the failure mode when it is ignored.
- **Human approvals, and runtime lock-in escape. Source** — define it precisely, state when it applies, and name the failure mode when it is ignored.
- **AWS AgentCore docs, checked 2026-12-26, https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/what-is-bedrock-agentcore.html** — define it precisely, state when it applies, and name the failure mode when it is ignored.

## How to reason about it in an interview

1. **Clarify** — scope, users, scale, and the metric that defines success.
2. **Structure** — break Agent runtime choices per cloud: AgentCore Runtime/Harness vs Agent Runtime vs Foundry Agents vs own containers into components or decision points before solving any of them.
3. **Quantify** — put rough numbers on scale, consistency, availability, cost and operability; labelled hypothetical numbers beat hand-waving.
4. **Decide** — pick an option, name what you are giving up, and state the evidence that would flip you.
5. **Guardrail** — failure modes, monitoring, rollback, and the human in the loop where one is needed.

## Worked example (hypothetical)

Suppose a team must apply Agent runtime choices per cloud: AgentCore Runtime/Harness vs Agent Runtime vs Foundry Agents vs own containers under a fixed deadline with imperfect data. The winning move is rarely the most sophisticated option: it is the simplest version that (a) is measurable within one release cycle, (b) fails safely, and (c) leaves an upgrade path. State the baseline, the expected delta on the primary metric, the cost per unit of improvement, and the kill criterion before building. Numbers in an interview answer should be labelled as assumptions and sensitivity-checked: "if adoption is half my estimate, the decision still holds because...".

## Follow-up questions to expect

- How would you measure whether Agent runtime choices per cloud: AgentCore Runtime/Harness vs Agent Runtime vs Foundry Agents vs own containers is working, and what is your guardrail metric?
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

- Explain Agent runtime choices per cloud: AgentCore Runtime/Harness vs Agent Runtime vs Foundry Agents vs own containers in 60 seconds without jargon, then again in 3 minutes with depth.
- Give one example where it is the wrong choice, and say what you would do instead.
- Sketch the measurement plan: metric, baseline, target, guardrail, review cadence.

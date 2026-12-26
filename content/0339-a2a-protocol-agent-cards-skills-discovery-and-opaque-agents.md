---
title: A2A protocol: Agent Cards, skills, discovery and opaque agents
group: 17 · Latest AI systems design
order: 339
---
# A2A protocol: Agent Cards, skills, discovery and opaque agents

> 17.1 Agent protocols: MCP, A2A & interoperability · Priority P0

## Why this matters

A2A protocol: Agent Cards, skills, discovery and opaque agents is a load-bearing topic: interviewers probe it because it separates memorised vocabulary from judgement about a real architecture decision. A strong answer connects the concept to scale, consistency, availability, cost and operability — in that order — and states the trade-off explicitly instead of listing features.

## Core intuition

Agent2Agent lets one agent delegate to another it cannot see inside: Agent Cards advertise identity, skills, interfaces and auth for discovery. Interview angle: opacity is the point — no shared prompts, memory or tools across org boundaries; trust comes from signed cards and auth, not inspection. Source: A2A Protocol docs (v1.0.0 reference), checked 2026-12-26, https://a2a-protocol.org/llms-reference.txt

Think of it as a contract: inputs you control, outputs you promise, and the conditions under which the promise fails. If you cannot state all three, you do not yet own the topic.

## Deep dive

- **Agent2Agent lets one agent delegate to another it cannot see inside** — define it precisely, state when it applies, and name the failure mode when it is ignored.
- **Agent Cards advertise identity** — define it precisely, state when it applies, and name the failure mode when it is ignored.
- **Interfaces and auth for discovery. Interview angle** — define it precisely, state when it applies, and name the failure mode when it is ignored.
- **Opacity is the point — no shared prompts, memory or tools across org boundaries** — define it precisely, state when it applies, and name the failure mode when it is ignored.
- **Trust comes from signed cards and auth, not inspection. Source** — define it precisely, state when it applies, and name the failure mode when it is ignored.
- **A2A Protocol docs (v1.0.0 reference), checked 2026-12-26, https://a2a-protocol.org/llms-reference.txt** — define it precisely, state when it applies, and name the failure mode when it is ignored.

## How to reason about it in an interview

1. **Clarify** — scope, users, scale, and the metric that defines success.
2. **Structure** — break A2A protocol: Agent Cards, skills, discovery and opaque agents into components or decision points before solving any of them.
3. **Quantify** — put rough numbers on scale, consistency, availability, cost and operability; labelled hypothetical numbers beat hand-waving.
4. **Decide** — pick an option, name what you are giving up, and state the evidence that would flip you.
5. **Guardrail** — failure modes, monitoring, rollback, and the human in the loop where one is needed.

## Worked example (hypothetical)

Suppose a team must apply A2A protocol: Agent Cards, skills, discovery and opaque agents under a fixed deadline with imperfect data. The winning move is rarely the most sophisticated option: it is the simplest version that (a) is measurable within one release cycle, (b) fails safely, and (c) leaves an upgrade path. State the baseline, the expected delta on the primary metric, the cost per unit of improvement, and the kill criterion before building. Numbers in an interview answer should be labelled as assumptions and sensitivity-checked: "if adoption is half my estimate, the decision still holds because...".

## Follow-up questions to expect

- How would you measure whether A2A protocol: Agent Cards, skills, discovery and opaque agents is working, and what is your guardrail metric?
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

- Explain A2A protocol: Agent Cards, skills, discovery and opaque agents in 60 seconds without jargon, then again in 3 minutes with depth.
- Give one example where it is the wrong choice, and say what you would do instead.
- Sketch the measurement plan: metric, baseline, target, guardrail, review cadence.

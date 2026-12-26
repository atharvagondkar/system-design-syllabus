---
title: Handoffs and swarm routing
group: 17 · Latest AI systems design
order: 347
---
# Handoffs and swarm routing

> 17.2 Multi-agent systems design · Priority P1

## Definition

A **handoff** is a transfer of conversational control from one agent to another: the receiving agent takes over the interaction, with its own instructions, tools, and often model, while inheriting some or all of the conversation history. **Swarm routing** (popularised by OpenAI's Swarm experiment, then productised in the Agents SDK as handoffs) builds a system from many lightweight agents that hand off to each other based on the conversation, with no central orchestrator owning a global plan. Routing is decided locally, by whichever agent currently holds control, typically by exposing "transfer to X" as a tool the model can call.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| agent A (context)  |     | handoff packet     |     | agent B            |
|                    | --> |                    | --> | (specialist)       |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- routing / swarm ----+
```

## Intuition

Picture a phone tree that actually works: a triage agent greets you, recognises a billing problem, and transfers you to billing, who can transfer you to refunds. Nobody has the master plan; competence is local. This fits conversational products where the "task" is really "be the right specialist for whatever the user says next", and where specialisation is mostly about instructions and tools, not parallel computation. It fits poorly when the work needs decomposition and synthesis — that is orchestrator territory.

## How it works

Each agent is defined by a name, instructions, a tool set, and a list of agents it may hand off to. The runtime loop is small:

```
current = triage_agent
while True:
    response = model(current.instructions, history, current.tools + handoff_tools(current))
    if response calls transfer_to(X): current = X; history += handoff_note; continue
    if response calls a tool: execute, append result, continue
    else: return response to user
```

Three design decisions dominate. **(1) History transfer:** pass full history (simple, but the specialist inherits irrelevant context and possibly instructions meant for triage), pass a summary, or pass structured state (account ID, intent, verified flags) plus recent turns. Most production systems pass structured context variables plus trimmed history. **(2) Handoff triggers:** model-decided via tool call (flexible, occasionally wrong), rule-based on intent classification (predictable, brittle), or hybrid — rules for compliance-critical routes, model for the rest. **(3) Return paths:** can billing hand back to triage? Bidirectional graphs risk ping-ponging; add a handoff budget per session and detect A→B→A cycles.

Because each agent is just a prompt plus tools, swarms are cheap to extend: adding a "retention offers" agent is a new prompt and one edge from billing. Guardrails, however, must be re-applied per agent — every agent that can speak to the user needs output policy, and every agent with tools needs its own allowlist.

## Worked example

Hypothetical: a telecom support bot with triage, billing, technical, and retention agents. Of 10,000 daily sessions, triage resolves 35% directly, hands 30% to billing, 25% to technical, 10% to retention. Suppose model-decided routing is 92% accurate versus 85% for a keyword router, and a misroute costs an extra handoff plus ~2 minutes of user time. Model routing misroutes 800 sessions/day versus 1,500 — but each routing decision is a model call; if triage already runs a model to greet and classify, the marginal cost is near zero because the handoff is one tool call inside that same turn. Add a cap of 4 handoffs per session: if 0.5% of sessions hit the cap (50/day), route those to a human with the full transcript, which is exactly the population most likely to be frustrated.

## Comparisons & trade-offs

| Approach | Control flow | Best for | Main risk |
|---|---|---|---|
| Swarm handoffs | Local, peer-to-peer | Conversational specialisation, support routing | Loops, no global plan, inconsistent policy |
| Orchestrator–worker | Central lead delegates | Parallel research, synthesis tasks | Bottleneck, brief overhead |
| Single agent, many tools | One loop | Small tool sets, coherent tasks | Prompt bloat, tool confusion as scope grows |
| Deterministic workflow + LLM nodes | Graph defined in code | Compliance-heavy, predictable flows | Rigid; every path must be anticipated |
| Intent classifier → specialist | Rule/model routing up front | Stable, well-separated intents | Mid-conversation intent shifts handled badly |

## Failure modes & traps

- **Ping-pong loops:** billing and retention keep transferring to each other; enforce a handoff budget and cycle detection, then escalate.
- **Context leakage:** full history includes triage's internal reasoning or another customer's data from a shared session bug; pass structured state deliberately.
- **Specialist amnesia:** the opposite — handing off with no summary forces the user to repeat themselves; include intent, verified identity, and attempted steps.
- **Policy drift across agents:** one agent offers refunds it should not; shared policy layer and per-agent tool allowlists, tested per agent.
- **Handoff as escape hatch:** agents learn to transfer hard cases instead of attempting them; monitor handoff rate per agent as a quality metric.
- **No owner of the outcome:** with control passing around, define who writes the final summary/CRM note — usually the last agent, enforced by the runtime.

## Interview follow-ups

**Q: Handoff versus calling a subagent as a tool?** A: A handoff transfers control and the user relationship; a subagent-as-tool returns a result to the caller, who stays in charge. Use handoffs for conversational routing, tools for bounded subtasks.

**Q: How much history crosses a handoff?** A: Structured context (IDs, intent, verification state) plus a short summary and recent turns — enough to avoid repetition, not so much that the specialist inherits noise or stale instructions.

**Q: How do you prevent routing loops?** A: Per-session handoff cap, A→B→A cycle detection, and a defined escalation target (human or a senior agent) when the cap trips.

**Q: Model-decided or rule-based routing?** A: Hybrid — deterministic rules for regulated or high-risk routes, model judgement for the long tail, with routing accuracy measured on labelled transcripts.

**Q: How do you evaluate a swarm?** A: Per-agent resolution rate, handoff accuracy, loop rate, and end-to-end session success; a swarm can look fine per agent while sessions fail between agents.

## Cheat sheet

- Handoff = control transfer; implemented as a `transfer_to(X)` tool call.
- Swarm = many prompt+tool specialists, local routing, no global plan.
- Pass structured state + summary, not raw full history by default.
- Cap handoffs per session; detect cycles; escalate to human.
- Every user-facing agent needs policy + tool allowlist; monitor handoff rates.
- Choose swarm for conversation routing, orchestrator for decomposition/synthesis.

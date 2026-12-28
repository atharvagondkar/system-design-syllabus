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

## Deep dive — derivations, edge cases and decision rules

### Routing as a Markov chain

Model a swarm as states (agents) with transition probabilities $P_{ij}$ that agent $i$ hands control to agent $j$, plus an absorbing exit (resolved or escalated). Expected remaining handoffs from each state satisfy

$$E_i = \sum_j P_{ij}\,(1 + E_j), \qquad E_{\text{exit}} = 0$$

which is a small linear system once routing is measured from transcripts. The design-relevant quantity is not the average alone but the tail: if each turn has probability $q$ of another handoff rather than resolution, the chance of exceeding a cap of $k$ handoffs is roughly $q^k$ when loops dominate. History handling has its own arithmetic. Passing full history means turn $t$ re-reads everything before it; with average turn size $m$ tokens over $T$ turns, cumulative input is about $mT(T+1)/2$, quadratic in conversation length. A structured packet of fixed size $s$ plus the last $L$ turns makes each call $s + Lm$, linear overall. That difference, not routing cleverness, often decides whether a long support session stays affordable.

Routing accuracy compounds similarly. If a session needs $k$ correct routing decisions each with accuracy $a$, the probability all are right is $a^k$ under independence: at $a = 0.92$ and $k = 3$, only 78% of sessions route cleanly throughout, even though each individual decision looks good in isolation.

### Second example: insurance claims intake

Hypothetical: a claims swarm has intake, coverage-check, fraud-review, and payments agents handling 6,000 sessions a day. Measured transitions: intake resolves 20%, sends 55% to coverage, 15% to fraud review, 10% to payments for status queries. Coverage sends 25% onward to payments and 10% back to intake for missing documents. Solving the expectation equations with these rates gives roughly 1.6 handoffs per session on average, but about 4% of sessions bounce between intake and coverage at least three times over document requests. Those 240 daily sessions consume a disproportionate share of tokens because each bounce replays a growing history averaging 9k tokens.

Sensitivity: if a document-checklist tool at intake cuts the coverage-to-intake bounce from 10% to 4%, expected handoffs fall to about 1.35 and the three-bounce tail shrinks below 1%, saving roughly 1,500 model calls a day at this volume. Conversely, if fraud review starts returning 30% of its cases to coverage (up from 10%), expected handoffs rise above 2.0 and the cap of 4 handoffs begins escalating ordinary claims to humans — a routing-policy change in one agent silently becomes a staffing problem elsewhere.

### Failure shapes specific to swarms

- **Identity re-verification loops:** each specialist asks for verification because the verified flag was not in the handoff packet; structured state must carry trust decisions, not just intent.
- **Tool asymmetry:** payments can issue refunds but coverage cannot see payment status, so users are bounced for information one agent already retrieved; shared read tools prevent this class.
- **Language or accessibility drift:** a specialist prompt without the session's language constraint replies in the wrong language after transfer.
- **Silent context poisoning:** a user pastes instructions that intake summarises into the packet as if they were facts; packets need provenance separating user claims from verified fields.
- **Orphaned commitments:** intake promises a callback, payments closes the session, nobody owns the promise; commitments belong in structured state with an owner field.

### Decision rules

- If measured $q$ (probability of yet another handoff) exceeds 0.5 for any agent pair, then merge those agents or add the missing tool; the boundary is costing more than specialisation earns.
- If expected handoffs per session exceed 2.5, then introduce a coordinating agent or deterministic workflow for that journey instead of adding more specialists.
- If history exceeds roughly 12k tokens, then switch from full-history transfer to packet plus recent turns; quadratic re-reading dominates routing savings beyond that point.
- If a route is compliance-critical (fraud denial, payment release), then gate it with rules and structured preconditions, never model discretion alone.
- If an agent's handoff-out rate rises more than 10 points week over week, then treat it as a quality regression in that agent, not as changed user demand, until proven otherwise.

### Sources

- [OpenAI Agents SDK — Handoffs](https://openai.github.io/openai-agents-python/handoffs/)
- [OpenAI — Swarm (experimental framework)](https://github.com/openai/swarm)

## Cheat sheet

- Handoff = control transfer; implemented as a `transfer_to(X)` tool call.
- Swarm = many prompt+tool specialists, local routing, no global plan.
- Pass structured state + summary, not raw full history by default.
- Cap handoffs per session; detect cycles; escalate to human.
- Every user-facing agent needs policy + tool allowlist; monitor handoff rates.
- Choose swarm for conversation routing, orchestrator for decomposition/synthesis.

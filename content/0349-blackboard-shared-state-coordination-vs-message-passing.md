---
title: Blackboard / shared-state coordination vs message passing
group: 17 · Latest AI systems design
order: 349
---
# Blackboard / shared-state coordination vs message passing

> 17.2 Multi-agent systems design · Priority P1

## Definition

**Blackboard coordination** gives agents a shared state store — the blackboard — where they read and write structured entries (facts, partial results, hypotheses, tasks) and react to changes, without addressing each other directly. **Message passing** coordinates by explicit messages between named agents: requests, results, handoffs. The blackboard pattern comes from 1970s–80s AI (HEARSAY-II speech understanding), where independent "knowledge sources" incrementally built up a shared interpretation. In modern agent systems the blackboard is usually a database or key-value store with a schema, versioning, and change notifications; message passing is queues, RPC, or handoff tool calls.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| agents write       |     | blackboard (shared |     | agents             |
|                    | --> | state)             | --> | read/subscribe     |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- vs message passing ----+
```

## Intuition

Message passing is email: directed, ordered per sender, but you must know who needs to know. A blackboard is a shared lab notebook on the wall: anyone can see the current state of the problem, add a finding, or notice that a needed piece just appeared. The notebook wins when the set of contributors and the order of contributions are unpredictable — opportunistic problem solving. Email wins when workflow is known and accountability matters: this request, to this agent, answered by this time. Most production systems end up hybrid: messages for control, shared state for data.

## How it works

A workable blackboard needs more engineering than "a shared dict". **Schema:** typed sections (e.g. `facts`, `hypotheses`, `tasks`, `decisions`) with entry structure — author, timestamp, confidence, provenance, supersedes-links. **Concurrency control:** agents write concurrently, so use optimistic locking with version numbers or append-only entries; last-writer-wins silently destroys findings. **Triggering:** agents either poll, subscribe to change events (pub/sub on section updates), or a scheduler wakes agents whose preconditions match new entries — the classic knowledge-source activation model. **Visibility control:** which agents may read/write which sections; a writer agent should not overwrite the verifier's verdicts. **Compaction:** the board grows; summarise or archive stale entries so agents are not re-reading the entire history every activation — reading cost is the hidden tax.

```
entry = {id, section, author, version, confidence, provenance, payload, supersedes?}
write: compare-and-swap on version; append-only for facts/findings
activation: on new entry matching agent's subscription -> schedule agent
read cost per activation ~ size of relevant sections -> index + summarise
```

Message passing has the opposite profile: delivery semantics (at-least-once, ordering per channel), backpressure via queues, and clear request/response correlation — but state is scattered across agents' contexts, and a new agent joining mid-task must be briefed by someone. The hybrid that recurs in practice: an orchestrator sends task messages, workers write results to shared state, and the orchestrator reads state to decide next steps. LangGraph-style state graphs formalise this: nodes (agents) read and update a shared typed state object, with reducers defining how concurrent updates merge.

## Worked example

Hypothetical: an incident-investigation system with agents for logs, metrics, deploys, and tickets. With message passing, a coordinator must know to ask the deploy agent after the metrics agent finds an anomaly at 14:03 — every investigative path is pre-scripted. With a blackboard, the metrics agent posts `anomaly: error_rate spike 14:03, service=checkout`; that entry triggers the deploy agent (subscribed to anomalies) which posts `deploy: checkout v482 at 13:58`; that triggers the log agent to fetch errors for v482. No coordinator scripted that chain. Costs: if the board accumulates 300 entries averaging 200 tokens and each activation reads its subscribed sections totalling 8,000 tokens, 40 activations cost 320k read tokens — so section indexing and summarising resolved hypotheses are not optional. Hypothetical numbers, but the shape is real: blackboards trade coordination simplicity for read amplification.

## Comparisons & trade-offs

| Dimension | Blackboard / shared state | Message passing |
|---|---|---|
| Coupling | Agents coupled to schema, not each other | Agents coupled to recipients and protocols |
| Workflow | Emergent, opportunistic | Explicit, traceable request/response |
| Adding an agent | Subscribe to sections; no rewiring | Update senders/routing |
| Accountability | Diffuse — who owns the answer? | Clear per message |
| Consistency risk | Concurrent writes, stale reads | Duplicated/out-of-order delivery |
| Cost profile | Read amplification as board grows | Briefing cost for new participants |
| Debugging | Inspect board state at time T | Replay message log |

## Failure modes & traps

- **Unstructured board:** free-text entries no agent can reliably parse; schema and provenance are what make it a system rather than a chat log.
- **Write conflicts:** two agents updating the same hypothesis; append-only entries with supersedes-links beat in-place edits.
- **Trigger storms:** every entry wakes every agent, which writes entries that wake everyone again; subscription filters, debounce, and activation budgets.
- **Stale-state decisions:** an agent acts on a board snapshot that changed mid-reasoning; version checks before committing actions.
- **Nobody owns completion:** emergent systems may never declare done; a designated finisher agent or explicit completion criteria on the board.
- **Confidentiality bleed:** shared state tempts over-sharing; per-section ACLs, especially with multi-tenant data.

## Interview follow-ups

**Q: When does a blackboard beat an orchestrator?** A: When the investigative path is unpredictable and contributors are heterogeneous — incident response, research synthesis — so pre-scripting who asks whom is impossible.

**Q: How do you stop read costs exploding?** A: Sectioned schema with indexes, subscriptions so agents read only relevant sections, summarisation of resolved entries, and passing deltas rather than full board state.

**Q: How do agents know when to act?** A: Change subscriptions with precondition matching, plus a scheduler enforcing activation budgets; polling only as a fallback.

**Q: Who declares the task finished?** A: Explicit completion criteria evaluated by a designated agent or the runtime — never left to emergence.

**Q: Is LangGraph state a blackboard?** A: Close cousin: typed shared state with reducers for merging node updates, but control flow is an explicit graph rather than opportunistic activation.

## Cheat sheet

- Blackboard = shared typed state, opportunistic activation; message passing = directed, accountable.
- Entries need author, version, confidence, provenance; append-only beats overwrite.
- Subscriptions + activation budgets prevent trigger storms.
- Read amplification is the tax: index, section, summarise.
- Hybrid default: messages for control, shared state for data.
- Completion must be owned explicitly.

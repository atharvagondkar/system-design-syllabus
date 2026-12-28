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

## Deep dive — derivations, edge cases and decision rules

### Stability condition for opportunistic activation

A blackboard is a feedback system: entries trigger agents, agents write entries. Let each activation write on average $w$ entries, and each entry trigger on average $t$ further activations. The branching factor is $R = wt$, and total activations from one seed entry follow a geometric series,

$$A = 1 + R + R^2 + \cdots = \frac{1}{1-R} \quad (R<1)$$

At $R = 0.5$ one seed causes about 2 activations; at $R = 0.9$, about 10; at $R \ge 1$ the board never quiesces without budgets. Subscription filters, deduplication, and write throttles are really mechanisms for keeping $R$ comfortably below 1. Read cost multiplies the pain: if the board holds $B$ tokens in sections an agent subscribes to, and it activates $A$ times, it re-reads roughly $A \times B$ tokens unless it receives deltas. Delta delivery changes the term to the size of new entries only, which is why change feeds beat snapshot reads once boards grow past a few thousand tokens.

Write conflicts follow a birthday-style calculation. If $m$ agents write concurrently into $K$ independently versioned keys, expected colliding pairs are near $\binom{m}{2}/K$. Fine-grained keys (per entity, per hypothesis) raise $K$ and make optimistic locking almost free; a single shared summary key makes collisions routine.

### Second example: catalogue enrichment for a marketplace

Hypothetical: seller listings are enriched by agents for attributes, pricing anomalies, image quality, and policy risk, all writing to a shared listing board. Each listing starts with one seed entry. Per activation, agents write on average $w \approx 2.5$ entries and each entry triggers $t \approx 0.25$ further activations, giving $R \approx 0.63$ and about $1/(1-0.63) \approx 2.7$ activations per seed — healthy. Board size per listing reaches 14k tokens; with delta reads each activation sees about 1.2k new tokens, so read cost per listing stays near 3–4k tokens. Snapshot reads would cost $2.7 \times 14\text{k} \approx 38$k, ten times more, for identical decisions.

Sensitivity: add a "similar listings" agent that writes a comparison entry whenever any price entry changes, and let price entries retrigger it. If that raises $t$ to 0.45, then $R \approx 1.13$ and the board oscillates: price comparisons spawn re-pricing checks that spawn new comparisons. Nothing in any single agent is wrong; the system-level fix is a write budget per listing and a rule that comparison entries do not trigger their own author class, bringing $R$ back under 0.8.

### Where boards quietly go wrong

- **Tombstone blindness:** an entry is superseded, but an agent that read the old version acts minutes later; actions must re-check version at commit time.
- **Confidence laundering:** a hypothesis posted at 0.4 confidence is quoted by another agent as a fact, then reposted at 0.8; confidence must be computed from provenance, not copied.
- **Hot-key contention:** every agent updates one status field, serialising the system through compare-and-swap retries; split status by section.
- **Subscription creep:** each team adds triggers "just in case", raising $t$ until trigger storms appear in production rather than in tests.
- **Board as audit log:** using the operational board for compliance history mixes retention needs; archive events separately with immutable storage.

### Decision rules

- If measured $R$ exceeds 0.8 sustained, then tighten subscriptions or add per-entity activation budgets before adding agents; the system is near non-quiescence.
- If subscribed sections exceed about 8k tokens, then deliver deltas with version cursors instead of snapshots.
- If two agents must agree on exactly one value before acting, then use a transactional claim on that key rather than hoping board convergence happens first.
- If an entry can trigger its own author, then require a progress measure (new evidence, changed value) or suppress self-triggering explicitly.
- If completion matters commercially, then name a finisher that evaluates explicit criteria; emergence is not a deadline.

### Sources

- [Erman et al. — The Hearsay-II speech-understanding system (original paper)](https://dl.acm.org/doi/10.1145/356810.356816)
- [PostgreSQL documentation — SELECT locking clause](https://www.postgresql.org/docs/current/sql-select.html)

## Cheat sheet

- Blackboard = shared typed state, opportunistic activation; message passing = directed, accountable.
- Entries need author, version, confidence, provenance; append-only beats overwrite.
- Subscriptions + activation budgets prevent trigger storms.
- Read amplification is the tax: index, section, summarise.
- Hybrid default: messages for control, shared state for data.
- Completion must be owned explicitly.

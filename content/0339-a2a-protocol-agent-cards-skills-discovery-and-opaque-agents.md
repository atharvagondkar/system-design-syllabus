---
title: A2A protocol: Agent Cards, skills, discovery and opaque agents
group: 17 · Latest AI systems design
order: 339
---
# A2A protocol: Agent Cards, skills, discovery and opaque agents

## Definition
The Agent2Agent (A2A) protocol standardises communication between independent AI agents: a client agent discovers a remote agent via its Agent Card (a JSON document describing identity, endpoint, capabilities, skills, input/output modes, and auth requirements), then sends messages that create tasks the remote agent works on, returning messages and artefacts. Agents are opaque: clients interact through declared skills and task outcomes, not by inspecting the remote agent's internal tools, prompts, or state.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| client agent       |     | Agent Card         |     | remote opaque      |
|                    | --> | discovery          | --> | agent              |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- task + artifacts ----+
```

## Intuition
MCP connects a model to tools; A2A connects an agent to another agent — a colleague, not a calculator. You do not reach inside a colleague's process; you brief them, they work (possibly for a long time, possibly asking clarifying questions), and they deliver a result. The Agent Card is their professional profile: what they do, how to reach them, what credentials they require, and what formats they accept.

## How it works / Formal theory
Discovery: Agent Card served at `/.well-known/agent-card.json` on the agent's domain (or via a registry), containing name, description, version, supported interfaces/endpoint URLs, capabilities (streaming, push notifications, extended Agent Card), skills (id, name, description, tags, examples, input/output modes), security schemes, and provider info. A2A's latest released specification is 1.0.0 (previous: 0.3.0, 0.2.6, 0.1.0); clients send `A2A-Version: 1.0` (Major.Minor only) and an empty version is interpreted as 0.3 for compatibility. Clients select agents by matching task needs to declared skills; cards may be signed for authenticity in enterprise settings.

Interaction: client sends a message (parts: text, files, structured data) optionally referencing a context; server creates or continues a task, returning task state and eventually artefacts (the deliverables: documents, data, files) distinct from conversational messages. A2A 1.0 is layered: a canonical data model (normatively `spec/a2a.proto`), abstract operations (Send Message, Send Streaming Message, Get/List/Cancel Task, Get Agent Card), and JSON-RPC, gRPC and HTTP/JSON bindings; SSE carries streaming updates and webhooks carry push notifications on long tasks. Authentication is standard web auth (OAuth, API keys, mTLS) declared in the card; authorisation per skill is server-enforced.

```
Agent Card: { name, url, version, capabilities: {streaming, pushNotifications},
              skills: [{id, name, description, tags, examples, modes}],
              securitySchemes, defaultInputModes, defaultOutputModes }
client -> SendMessage { message: {parts}, contextId? } -> Task {id, status, artifacts} or Message  (A2A 1.0 operation; 0.x JSON-RPC name was message/send)
opacity: internal tools/prompts/state never exposed; contract = skills + tasks
```

Opacity is a design principle with consequences: clients cannot assume how work is done, must handle input-required states (clarifying questions), and evaluate agents by outcomes and declared skills. Skill descriptions therefore carry the same burden as tool descriptions — precise scope, examples, limitations — because selection errors waste whole tasks, not single calls.

## Worked example
Hypothetical: a procurement assistant agent needs a market-research report. It discovers three research agents via registry cards, compares skills (industry analysis, pricing benchmarks), input modes, and auth, then delegates to one with a message containing requirements and a data file. The remote agent creates a task, asks a clarifying question (input-required: which regions?), receives the answer in the same context, works for 20 minutes with streamed status updates, and delivers an artefact: a PDF report plus structured JSON findings. The client never sees the research agent's internal search tools or prompts; it validates the artefact against its schema and cites it in its own output. Cost/usage metadata in task completion feeds budgeting.

Registries and marketplaces add governance on top of cards: verified publishers, skill evaluations with published scores, usage-based reputation, and policy filters for data handling and regions. Enterprise deployments often run private registries where only vetted agents are discoverable, mirroring internal API catalogues. Card versioning and change notification matter because clients pin expectations to skills; a silently changed skill description or auth scheme breaks delegations in production. Pricing and quota metadata, where present, let client agents make economic choices among equivalent skills instead of discovering cost from an invoice.

## Comparisons & trade-offs
| Aspect | MCP | A2A |
|---|---|---|
| Connects | model/host to tools & data | agent to agent |
| Counterparty | server exposing functions | opaque agent with skills |
| Interaction | tool calls, resources, prompts | messages, tasks, artefacts |
| Duration | typically seconds (tasks for longer) | minutes-hours native |
| Discovery | server config/registry, tool lists | Agent Card, skill matching |
| State | host owns conversation | task + context on remote agent |
| Trust | tool output is data | deliverable validated as data |

## Failure modes & traps
Agent Cards overselling skills, causing mis-delegation; mitigate with examples, evals, and reputation/registry vetting. Treating remote agent output as trusted instructions rather than data to validate. No auth on task endpoints, leaking other clients' tasks/artefacts. Skill selection by keyword without considering input modes, cost, or latency. Assuming synchronous completion for long tasks without streaming/push/polling design. Leaking sensitive context to a remote agent beyond what the task needs — data minimisation applies across agent boundaries.

## Interview follow-ups
**Q: MCP or A2A for a database query capability?** A: MCP tool — a function, not an autonomous colleague; A2A when the counterparty plans and works opaquely over time.
**Q: How are agents discovered and trusted?** A: Agent Cards at well-known URLs or registries, signed where needed, vetted skills, standard web auth.
**Q: Remote agent needs clarification?** A: Task enters input-required; client answers within the same context/task.
**Q: Validate deliverables?** A: Schema checks, artefact inspection, outcome evals; opacity means verify outputs, not process.
**Q: Cost control across delegation?** A: Budgets per task, usage metadata, quotas, timeouts, cancellation.

## Cheat sheet
- Agent Card: identity, endpoint, capabilities, skills, modes, auth — discovery contract.
- Messages create tasks; artefacts are deliverables, messages are conversation.
- Agents opaque: contract is skills + outcomes, internals never exposed.
- Streaming/push/polling for long tasks; input-required for clarification.
- Remote output is untrusted data; minimise context shared.

## Primary sources


- Agent2Agent Protocol Specification (latest released 1.0.0; Agent Card, operations, bindings, task states): https://a2a-protocol.org/dev/specification/
- Agent2Agent Protocol Specification 0.3.0 (legacy method/state names, for migration contrast): https://a2a-protocol.org/v0.3.0/specification/

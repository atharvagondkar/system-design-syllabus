---
title: MCP ↔ A2A composition: MCP inside an A2A agent, A2A agent as MCP tool, MCP server delegating via A2A
group: 17 · Latest AI systems design
order: 342
---
# MCP ↔ A2A composition: MCP inside an A2A agent, A2A agent as MCP tool, MCP server delegating via A2A

## Definition
MCP and A2A compose in three patterns: an A2A agent internally uses MCP servers as its tools; an A2A agent is exposed to a host as an MCP tool; and an MCP server delegates work to an A2A agent behind a tool interface. Composition lets each protocol do its job — MCP for model-to-tool/data access, A2A for agent-to-agent delegation — while the seam between them handles identity, consent, state translation, and trust boundaries explicitly.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| host --MCP-->      |     | A2A task           |     | agent --MCP-->     |
| wrapper            | --> | delegation         | --> | tools              |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- state + identity mapping ----+
```

## Intuition
Think of an organisation: MCP is how an employee uses software systems; A2A is how employees delegate to each other. A specialist agent (A2A) uses databases and APIs via MCP internally. A host that only speaks MCP can still hire that specialist by wrapping it as a tool. And an MCP server can quietly subcontract a complex request to an agent, presenting a simple tool surface. Each pattern is legitimate; confusion arises when the seam hides autonomy, cost, or data sharing from the party who should consent.

## How it works / Formal theory
Pattern 1, MCP inside an A2A agent: the agent's internal loop is an MCP host; it connects to MCP servers for search, databases, code execution. Externally it publishes an Agent Card with skills; internally, tool choice is its own business (opacity). Design duties: per-task credential scoping for MCP servers, budgets so one delegated task cannot burn unbounded tool/model spend, and audit linking A2A task ID to internal MCP calls for debugging without exposing them to the client.

Pattern 2, A2A agent as MCP tool: a wrapper MCP server exposes tools like delegate_research(question) that create A2A tasks, wait or return task handles (MCP long-running tasks mapping to A2A task states), and return artefacts as tool results. Translation: MCP tool arguments → A2A message parts; A2A input-required → MCP elicitation/MRTR input_required; A2A artefacts → structured tool output; cancellation propagates both ways. The host model sees a tool, but the wrapper must disclose in the tool description that it delegates to an autonomous agent with latency/cost characteristics, so selection and consent are informed.

Pattern 3, MCP server delegating via A2A: a domain MCP server (e.g. travel) handles simple tools directly and delegates complex planning to a specialist A2A agent. The server becomes an A2A client; identity propagation uses token exchange (never passthrough), data minimisation limits what context crosses, and results are validated before returning as tool output.

```
P1: client --A2A--> agent --MCP--> tools/data        (opacity preserved)
P2: host --MCP--> wrapper tool --A2A--> agent        (agent as tool)
P3: host --MCP--> domain server --A2A--> specialist  (subcontracting)
seam duties: identity/token exchange, consent disclosure, state mapping,
             budgets/timeouts, cancellation, audit correlation IDs
```

State mapping table is the engineering core: A2A 1.0 `TASK_STATE_SUBMITTED/WORKING/INPUT_REQUIRED/COMPLETED/FAILED/CANCELED` maps to MCP task working/input_required/completed/failed/cancelled, with progress and artefact streaming translated where supported.

## Worked example
Hypothetical: a support host speaks MCP. Pattern 2 wrapper exposes `investigate_incident` as a tool; calling it creates an A2A task on an SRE agent. That agent (Pattern 1) uses MCP servers for metrics, logs, and deploy history internally. Mid-task it needs approval to restart a service: A2A input-required becomes MCP input_required elicitation in the host, user approves, work resumes. The SRE agent delivers an artefact (root-cause report); wrapper returns it as structured tool output. Budgets: wrapper enforces 15-minute timeout and cost cap per delegation; cancellation from the host cancels the A2A task; audit correlates host session, MCP task, A2A task, and internal tool calls. Data shared with the SRE agent is limited to incident context, not the full support conversation.

## Comparisons & trade-offs
| Pattern | Wins when | Watch out for |
|---|---|---|
| MCP inside A2A agent | specialist autonomy with real tools | budget/credential scoping per task |
| A2A agent as MCP tool | MCP-only hosts need delegation | hidden autonomy/latency in tool UX |
| MCP server delegating via A2A | simple surface, complex backend | double identity translation, error mapping |
| Pure MCP (no A2A) | deterministic tool workflows | host must orchestrate everything |
| Pure A2A (no MCP) | agent collaboration only | agents still need tool access somehow |

## Failure modes & traps
Wrapper tools that hide delegation, so users/models expect instant deterministic answers from a 20-minute autonomous process. Token passthrough across the seam instead of token exchange, breaking audience binding. Cancellation/timeout not propagating, leaving orphaned agent tasks spending money. Input-required states dropped in translation, deadlocking tasks. Full conversation context forwarded to remote agents by default, oversharing data. Error states flattened to "failed" with no class, preventing retry decisions.

## Interview follow-ups
**Q: When wrap an agent as a tool vs native A2A?** A: When the host ecosystem is MCP-only or the delegation is a bounded sub-step; native A2A for peer collaboration and rich task UX.
**Q: Identity across the seam?** A: Token exchange with correct audiences, user context preserved for audit, least-privilege scopes per hop.
**Q: Map input-required both ways?** A: A2A input-required ↔ MCP elicitation/MRTR; preserve schema and task correlation.
**Q: Budget enforcement?** A: Per-delegation time/cost/tool-call caps at the wrapper, propagated as task constraints.
**Q: Debugging across protocols?** A: Correlation IDs linking host session, MCP task, A2A task, internal calls; logs at the seam.

## Deep dive — derivations, edge cases and decision rules

### The seam multiplies probabilities and adds latencies

Composing MCP and A2A, in any of the three patterns, inserts a translation seam whose costs compose arithmetically. Latencies add as $T_{\mathrm{total}}=T_1+T_2+T_3+n_{\mathrm{input}}T_{\mathrm{human}}$ across host-to-wrapper, wrapper-to-agent and agent-to-its-MCP-tools hops, plus any input-required round trips in both vocabularies. Success probabilities multiply: if the wrapper translation is 99% reliable, the delegated agent completes 95% of tasks, and its internal tool chain succeeds 97% of the time, end-to-end success is near

$$
P_{\mathrm{end}}=0.99 \times 0.95 \times 0.97 \approx 0.912
$$

before the host model does anything with the result. Nesting delegation to depth $d$, an agent wrapping an agent wrapping an agent, compounds the product as roughly $\prod_{j=1}^{d} q_j$ while making attribution harder, which is why depth limits belong in the design. Identity translation is the security analogue: each hop should exchange tokens for the next audience with narrowed scope, so privilege is monotonically non-increasing along the chain. State mapping is where semantics leak: A2A input-required must become MCP `input_required` with its schema intact, cancellation must propagate in both directions, and artefact streaming must not collapse into a single blocking tool result unless the host truly wants to wait. Budgets likewise need translation, from host tool-call limits into task time, cost and internal tool-call caps.

### A logistics exception agent behind a tool

Consider a hypothetical shipping host that speaks only MCP, exposing `resolve_delivery_exception` as a wrapper tool over an A2A logistics agent. That agent internally uses MCP servers for carrier tracking, warehouse inventory and customer messaging. A typical delegation runs 12 minutes, makes about 40 internal tool calls, and costs USD 2.40 in model and tool spend. The wrapper therefore cannot behave like an ordinary synchronous tool: it returns an MCP task handle mapped to the A2A task, streams progress, and surfaces an input-required prompt when the agent needs approval to pay a carrier surcharge. Sensitivity: if exception volume rises from 200 to 2,000 delegations daily, spend rises from USD 480 to USD 4,800 daily, and a per-delegation cap that looked generous becomes the main cost control; if agent success falls from 95% to 85% during a carrier outage, end-to-end success drops to roughly $0.99 \times 0.85 \times 0.97 \approx 0.816$, so the host needs a fallback path, such as queueing for human dispatchers, rather than retrying delegations blindly. Disclosing in the tool description that this is a minutes-long autonomous delegation prevents the host model from calling it inside a latency-sensitive loop.

### Seam-specific failure modes

The wrapper that hides delegation entirely sets false expectations of determinism, latency and price. Token passthrough across the seam breaks audience binding in exactly the way MCP auth forbids, now with an extra hop to audit. Context oversharing is tempting because forwarding the whole conversation is easiest; the remote agent should receive the incident slice, not the customer's full history. Error flattening, where A2A rejected, failed and canceled all become a generic tool error, destroys the host's ability to decide between retry, escalate and stop. Orphaned tasks arise when the host cancels but the wrapper never forwards cancellation, leaving an agent spending against a budget nobody owns. Correlation IDs must survive translation, linking host session, MCP task, A2A task and internal tool calls, or post-incident reconstruction becomes guesswork across two protocol logs.

### Composition rules

- If the host ecosystem is MCP-only and delegation is a bounded sub-step, then wrap the agent as a tool, but disclose autonomy, latency and cost in its description.
- If delegation depth would exceed two agent hops, then flatten the design or justify the compounded failure probability explicitly.
- If a hop needs credentials, then exchange tokens with narrowed scope; privilege must never increase across a seam.
- If the delegated work can exceed the host's synchronous timeout, then map it to a task handle with progress and cancellation in both protocols.
- If input-required, rejection, or cancellation cannot be represented faithfully in translation, then do not ship the wrapper until they can.

### Sources
- [Model Context Protocol architecture overview](https://modelcontextprotocol.io/docs/draft/learn/architecture)
- [Agent2Agent protocol specification](https://a2a-protocol.org/dev/specification/)

## Cheat sheet
- P1 agent uses MCP internally; P2 agent wrapped as MCP tool; P3 server subcontracts via A2A.
- Disclose delegation, latency, and cost in tool descriptions.
- Token exchange across seams; never passthrough; minimise shared context.
- Map task states, input-required, cancellation, and artefacts explicitly.
- Budgets, timeouts, and correlation IDs at every seam.

## Primary sources


- Model Context Protocol, Architecture overview (host/client/server, `server/discover`, deprecations): https://modelcontextprotocol.io/docs/draft/learn/architecture
- Model Context Protocol Blog, The 2026-07-28 Specification (stateless core, MRTR, Tasks extension, CIMD/DCR, deprecations): https://blog.modelcontextprotocol.io/posts/2026-07-28/
- Agent2Agent Protocol Specification (latest released 1.0.0; Agent Card, operations, bindings, task states): https://a2a-protocol.org/dev/specification/
- Agent2Agent Protocol Specification 0.3.0 (legacy method/state names, for migration contrast): https://a2a-protocol.org/v0.3.0/specification/

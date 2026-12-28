---
title: Agent gateway/router and AG-UI: agent-to-frontend event streaming
group: 17 · Latest AI systems design
order: 343
---
# Agent gateway/router and AG-UI: agent-to-frontend event streaming

> 17.1 Agent protocols: MCP, A2A & interoperability · Priority P1

## Definition

An **agent gateway/router** is the control point between clients and a fleet of agents, models, and tools: it authenticates the caller, selects a route (which agent, model tier, or tool set), enforces token, cost, and rate budgets, applies policy, and handles fallback when a provider fails. **AG-UI** (Agent–User Interaction Protocol, from the CopilotKit team) is the complementary southbound-to-frontend protocol: a typed, streaming event vocabulary by which an agent backend reports what it is doing to a user interface while a run is still in progress. The gateway decides *where work goes*; AG-UI decides *how progress is rendered* — the agent-to-frontend leg MCP (tools) and A2A (agents) leave unspecified.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| frontend UI        |     | agent              |     | agent run (AG-UI   |
|                    | --> | gateway/router     | --> | events)            |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- reconnect: replay/snapshot ----+
```

## Intuition

A chat API returning one blob after 40 seconds is unusable for an agent that plans, calls tools, edits state, and may need approval midway. The UI needs streaming text, tool cards, updating state — and must survive a laptop lid closing. So treat the run as an append-only event log with typed events, and the UI as a reducer folding events into view state. The gateway, meanwhile, is where routing economics live: cheap model first, escalate on low confidence, never let one tenant burn the shared provider quota.

## How it works

**Gateway responsibilities.** (1) Identity and tenancy: verify the token, attach tenant, user, and session IDs to every downstream call for tracing and billing. (2) Routing: rules or a classifier map intent, latency budget, data-residency, and context length to a target; e.g. summarisation to a small model, code repair to a frontier model with tools. (3) Budgets: per-request caps on tokens, tool calls, wall-clock, and dollars, checked *before* each model call, not after the invoice. (4) Resilience: timeouts per hop, retries only on idempotent steps, circuit breakers per provider, and fallback chains that degrade model tier rather than fail the run. (5) Policy: PII redaction, tool allowlists per tenant, and audit logging of prompts, tool arguments, and decisions.

**AG-UI event model.** A run emits lifecycle events (`RUN_STARTED`, `RUN_FINISHED`, `RUN_ERROR`, optionally `STEP_STARTED`/`STEP_FINISHED` per sub-step), text streaming (`TEXT_MESSAGE_START`, repeated `TEXT_MESSAGE_CONTENT` deltas, `TEXT_MESSAGE_END`), tool activity (`TOOL_CALL_START`, `TOOL_CALL_ARGS` deltas, `TOOL_CALL_END`, then a tool-result message), and shared-state synchronisation (`STATE_SNAPSHOT` for the full state object, `STATE_DELTA` carrying JSON Patch operations). `MESSAGES_SNAPSHOT` resyncs conversation history; `CUSTOM` and `RAW` are escape hatches. Transport is usually HTTP with Server-Sent Events, or WebSockets when the client must send interrupts upstream; AG-UI is transport-agnostic and also supports webhook-style delivery. Every event belongs to a `threadId`/`runId` pair, which is what makes reconnect possible: the client reconnects, asks for events after its last sequence number (or a fresh snapshot), and re-folds.

```
client state S0 --STATE_SNAPSHOT--> S1 --STATE_DELTA (JSON Patch)--> S2 --delta--> S3
reconnect: send lastSeq -> server replays events (lastSeq, now] or fresh snapshot if gap too old
cost check before each model call: spent + est_next_call <= min(request_budget, tenant_budget_left)
```

State deltas keep bandwidth small but create a correctness obligation: patches must apply to the exact base version, so include a state version and fall back to a snapshot on mismatch. Human-in-the-loop fits the same stream: the agent emits a tool call marked as requiring approval, pauses the run, and resumes when the UI posts the decision — the pause is a first-class run state, not a hung HTTP request.

## Worked example

Hypothetical: a support copilot handles 300 concurrent runs. Each run averages 8 model calls and 5 tool calls over 45 seconds. The gateway routes 70% of first turns to a small model at a hypothetical $0.15 per run and escalates 30% to a frontier model at $1.20, giving a blended $0.465 per run versus $1.20 for frontier-everything — a 61% saving, assuming escalation quality holds. AG-UI traffic: text deltas at roughly 20 tokens/second are tiny, but state snapshots of a 200 KB ticket object sent on every tool result would be 5 × 200 KB = 1 MB per run; sending JSON Patch deltas averaging 2 KB instead cuts that to about 10 KB plus one initial snapshot. If 5% of clients disconnect mid-run, replay from last sequence number avoids restarting runs that have already spent, say, $0.80 of model budget each.

## Comparisons & trade-offs

| Option | Strength | Weakness | Choose when |
|---|---|---|---|
| AG-UI typed events over SSE | Rich UI state, tool cards, approvals; simple one-way transport | Client must implement a reducer; snapshot/delta versioning discipline | Interactive agent products with shared state |
| Plain token streaming (OpenAI-style SSE deltas) | Trivial to adopt | No tool/state/approval semantics; UI infers everything | Chat-only surfaces |
| WebSocket custom protocol | Bidirectional, low latency | You invent event types, replay, and versioning yourself | Real-time collaboration, voice |
| Polling a run-status endpoint | Works through any proxy, easy retries | Laggy UX, wasted requests, no token streaming | Background/batch agents |

## Failure modes & traps

- **Delta without versioning:** a missed `STATE_DELTA` silently corrupts the UI's copy of state; the user then approves an action against stale data. Version every state and snapshot on mismatch.
- **Budget checked after the call:** a single long-context frontier call can exceed the whole request budget; estimate input tokens before dispatch.
- **Fallback that changes semantics:** retrying a non-idempotent tool call (send email, charge card) on a second provider can double-execute. Fallback is safe for model calls, dangerous for side effects.
- **Treating the stream as the record:** events are for rendering; persist the run's messages, tool results, and decisions in a store, or reconnect after server restart loses everything.
- **Unbounded event retention:** replay logs grow; cap retention by time/size and degrade to snapshot-only resync.
- **Leaking internals:** raw tool arguments may contain secrets or other tenants' data; the gateway must filter what reaches the frontend.

## Interview follow-ups

**Q: Why not just stream tokens and let the UI parse?** A: Parsing prose for tool calls and state is brittle and unversionable. Typed events separate text, tool activity, and state, so the UI renders each correctly and the protocol can evolve additively.

**Q: How do you handle a client disconnecting mid-run?** A: The run continues server-side under its `runId`; events are logged with sequence numbers. On reconnect the client presents its last sequence; the server replays the gap or sends `STATE_SNAPSHOT` plus `MESSAGES_SNAPSHOT` if the gap expired.

**Q: Where does routing intelligence live — gateway or agent?** A: Coarse, policy-driven routing (tenant, cost tier, residency, provider health) in the gateway; fine-grained decisions needing task context (escalate because the draft failed verification) inside the agent, which can request escalation through the gateway.

**Q: How do you stop one tenant starving others at the provider?** A: Per-tenant token and concurrency quotas at the gateway, queueing with fairness (e.g. weighted fair queueing), and reserving headroom so interactive traffic is not blocked by batch runs.

**Q: SSE or WebSockets for AG-UI?** A: SSE when the flow is mostly server-to-client and approvals/interrupts can be separate POSTs; WebSockets when the client sends frequent upstream signals such as voice frames or collaborative edits.

## Deep dive — derivations, edge cases and decision rules

### Snapshot-versus-delta break-even, and replay cost

AG-UI state synchronisation is a compression decision with a correctness obligation. Let state size be $S$ bytes, average JSON Patch delta be $d$ bytes, and updates per run be $u$. Sending a snapshot on every update costs $uS$; snapshot once plus deltas costs $S + u d$. Deltas win whenever $d$ is meaningfully below $S$, but they introduce version dependence: a delta applied to the wrong base corrupts the client's copy silently unless state carries a version and mismatch triggers a fresh `STATE_SNAPSHOT`. Replay after disconnect has similar arithmetic. If events average $e$ bytes and a run emits events at rate $f$ for duration $T$, the retained log is $e f T$ per run; multiplied by concurrent runs, retention policy becomes a storage budget, not an afterthought. The gateway side contributes routing economics: expected run cost under a cheap-first policy is

$$
E[C]=C_{\mathrm{small}}+p_{\mathrm{escalate}}\,C_{\mathrm{frontier}}+p_{\mathrm{fail}}\,C_{\mathrm{retry}}
$$

so escalation probability, not headline model price, is usually the lever. Budgets must be checked before each model call using estimated input tokens, because a single long-context call can overshoot a cap that post-hoc accounting merely records.

### A financial-adviser copilot under disconnects

Picture a hypothetical adviser copilot whose shared state is a client portfolio object of 350 KB, updated after each of 12 tool calls in a planning run. Snapshots every time move about 4.2 MB per run; one snapshot plus deltas averaging 3 KB moves roughly 386 KB, an elevenfold reduction that matters on branch-office connections. Sensitivity: if the state object is instead a small 8 KB form and deltas average 5 KB because most fields change each step, snapshots cost 96 KB against about 68 KB for deltas, a marginal saving that may not justify delta-versioning complexity. Disconnects change the calculus again: if 8% of 2,000 daily runs disconnect mid-run and replay from last sequence number saves re-running work averaging USD 0.60 of model spend, expected saving is $0.08 \times 2000 \times 0.60$, about USD 96 daily, against storing event logs capped at, say, 2 MB per run for 24 hours. Routing sensitivity is sharper: if escalation probability drifts from 25% to 45% because the small model's confidence threshold was tuned on easier questions, blended cost rises even though no price changed, so the gateway should alert on $p_{\mathrm{escalate}}$ itself.

### Where the frontend stream lies to you

A `STATE_DELTA` applied after a missed event produces a plausible but wrong portfolio, and the user may approve a trade against stale numbers; version checks and snapshot fallback are safety features here. Tool-call argument deltas can expose secrets or other tenants' identifiers if the gateway forwards raw internals to the browser, so filtering belongs before the stream, not in UI code. Approval pauses that are implemented as hung HTTP requests die with proxies; the pause must be a persisted run state resumed by a separate decision post. Fallback across providers is safe for model generation and dangerous for side-effecting tools, where a retry can duplicate an order. Event retention without caps grows until replay storage crowds out the run store, while retention too short converts every long disconnect into a full restart. Ordering assumptions also bite: clients should fold events in arrival sequence per run and treat timestamps as informational, not as a sorting key.

### Gateway and stream thresholds

- If average delta size exceeds about half the snapshot size, then simplify to snapshots and spend the complexity budget elsewhere.
- If state informs an approval, then version every snapshot and delta, and force resync on mismatch before enabling the approve control.
- If escalation probability moves more than a few points week over week, then investigate routing thresholds before renegotiating model prices.
- If a run can outlive a browser session, then persist run state and event sequence server-side; the stream is a view, never the record.
- If a tool has side effects, then exclude it from automatic provider fallback unless it carries an idempotency key.

### Sources
- [AG-UI events documentation](https://docs.ag-ui.com/concepts/events)
- [AG-UI core architecture documentation](https://docs.ag-ui.com/concepts/architecture)

## Cheat sheet

- Gateway = auth, routing, budgets, policy, fallback, audit; AG-UI = typed agent-to-frontend events.
- Event families: run lifecycle, text deltas, tool calls, `STATE_SNAPSHOT`/`STATE_DELTA` (JSON Patch), messages snapshot.
- Reconnect = `threadId` + `runId` + last sequence number; replay or snapshot.
- Check budget before each model call: `spent + estimated_next <= cap`.
- Fallback freely for model calls; never blindly for side-effecting tools.
- Persist run state server-side; the event stream is a view, not the database.

## Primary sources


- Model Context Protocol, Architecture overview (host/client/server, `server/discover`, deprecations): https://modelcontextprotocol.io/docs/draft/learn/architecture
- Model Context Protocol Blog, The 2026-07-28 Specification (stateless core, MRTR, Tasks extension, CIMD/DCR, deprecations): https://blog.modelcontextprotocol.io/posts/2026-07-28/
- Agent2Agent Protocol Specification (latest released 1.0.0; Agent Card, operations, bindings, task states): https://a2a-protocol.org/dev/specification/
- Agent2Agent Protocol Specification 0.3.0 (legacy method/state names, for migration contrast): https://a2a-protocol.org/v0.3.0/specification/
- AWS Documentation, Amazon Bedrock AgentCore overview (Harness, Runtime, Gateway, MCP/A2A): https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/what-is-bedrock-agentcore.html

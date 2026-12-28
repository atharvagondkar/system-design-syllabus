---
title: Agent runtime choices per cloud: AgentCore Runtime/Harness vs Agent Runtime vs Foundry Agents vs own containers
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 467
---

## Definition

An agent runtime is the managed or self-built environment that executes an agent loop: calling the model, invoking tools, holding session state and memory, enforcing timeouts and budgets, and emitting traces. Per cloud, the managed options include Amazon Bedrock AgentCore Runtime (with its Harness for assembling agents from configuration), Google's Agent Runtime within Gemini Enterprise Agent Platform (formerly Vertex AI Agent Engine), and Microsoft Foundry Agent Service. The alternative is running your own agent containers on Kubernetes or serverless compute, owning the loop, state store, and scaling yourself.

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           |   AgentCore Runtime/Harness vs Agent   |
           |    Runtime vs Foundry Agents vs own    |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

The agent loop itself is a few hundred lines of code; the runtime around it is the product. Sessions that survive restarts, tool credentials scoped per user, sandboxed code execution, long-running tasks that outlive a request, and traces that explain a 40-step run are where teams spend their quarters. Managed runtimes sell exactly that surrounding machinery. The price is opinionation: their session model, tool protocol, and deployment shape become your architecture, and leaving means rebuilding the machinery you rented.

## How it works / Formal theory

Evaluate a runtime on five axes. Execution model: request-scoped versus long-running sessions, maximum run duration, streaming of intermediate events, and whether human-in-the-loop pauses can suspend and resume. State: where conversation, memory, and artifacts live, their consistency, and exportability. Tool access: MCP support, gateway-mediated tool calls, per-user delegated credentials versus shared service accounts. Isolation: whether code execution and browsing run in sandboxes with network policy, and multi-tenant separation. Observability and control: trace completeness, token and cost budgets per run, kill switches, and eval hooks.

Capacity maths differs from stateless APIs because agents hold sessions:

```text
concurrent_sessions = arrival_rate x mean_session_duration   (Little's law)
cost_per_task       = model_tokens + tool_calls + runtime_seconds + storage
budget_guard        = max_steps, max_tokens, max_wall_clock per run
```

A hypothetical 20 sessions per second arriving with 90-second mean duration means 1,800 concurrent sessions, each potentially holding context and tool connections; runtime limits on concurrent sessions and per-session resources bind before compute does. Own containers invert the trade: full control of loop, state, and scaling, portable across clouds, but you build session persistence, sandboxing, and trace plumbing, and you operate them.

## Worked example

Hypothetical: a claims-processing agent runs 5-15 minutes per case, calls six internal tools, and pauses for human approval on payouts above a threshold. A request-scoped serverless function with a 15-minute ceiling and no durable pause is a poor fit. The team chooses a managed runtime with durable sessions and approval interrupts for the orchestration, keeps tools behind its own MCP gateway so tool credentials stay in its VPC, and exports traces via OpenTelemetry to its own backend. A second, simple FAQ agent with 20-second runs stays on plain containers because the managed session machinery buys nothing there. Runtime choice per workload, not per company, is the mature answer.

## Comparisons & trade-offs

| Option | Strength | Cost / lock-in | Fits |
|---|---|---|---|
| AgentCore Runtime/Harness | AWS identity, memory, gateway integration; framework-agnostic | AWS-shaped session and tool model | AWS estates, long-running agents |
| Google Agent Runtime | Gemini and Google data integration, ADK path | Google-shaped deployment | Google estates, search-grounded agents |
| Foundry Agent Service | Entra ID, Microsoft 365 data, OpenAI models | Azure-shaped governance | Microsoft estates, enterprise copilots |
| Own containers (K8s/serverless) | Full control, portable | You build sessions, sandbox, traces | Differentiated loops, multi-cloud, simple agents |

Verify current limits, session duration, concurrency, regions, before designing around any managed runtime; these services are young and limits move.

## Failure modes & traps

- Session state trapped in the runtime with no export, so migration means losing conversation history and memory.
- Tool credentials as one shared service account, so the agent acts with broader rights than the requesting user.
- No per-run budget: a looping agent burns tokens for hours before a human notices.
- Human approval implemented as polling a thread that times out, losing the run.
- Sandbox escape or unrestricted egress from code-execution tools.
- Designing for demo concurrency; session and tool-connection limits bind first in production.

## Interview follow-ups

**Q: Managed runtime or own containers?** A: Managed when durable sessions, approvals, sandboxing, and identity integration matter and match your cloud; own containers when the loop is simple, differentiated, or must be portable.

**Q: How do you size agent concurrency?** A: Little's law: arrival rate times mean session duration gives concurrent sessions; check runtime session and tool-connection limits against that.

**Q: How do you stop runaway agents?** A: Per-run caps on steps, tokens, wall clock, and tool calls, enforced by the runtime, plus a kill switch and alerting on cost per task.

**Q: Whose credentials do tools use?** A: Delegated per-user credentials where possible, scoped and short-lived, mediated by a gateway; never one omnipotent service account.

**Q: What must be exportable?** A: Session history, memory, prompts, tool definitions, and traces, in open formats, tested by actually exporting.

## Deep dive — derivations, edge cases and decision rules

### Checkpoint economics decide the runtime

A managed runtime is partly a checkpointing service. Each resumable step serialises conversation, tool results, and pending approvals; restoring replays or reloads that state. If a run takes $n$ steps, average state size is $s$ MB, and checkpointing happens every step, write volume per run is approximately

$$
V_{ckpt}=n\,s,\qquad T_{resume}\approx \frac{s}{B_{store}}+t_{cold}
$$

with $B_{store}$ the state-store bandwidth and $t_{cold}$ container or session cold-start time. For $n=40$ steps and $s=2.5$ MB, one run writes $100$ MB; at $20{,}000$ runs daily that is $2$ TB of writes, trivial in storage price but not in tail latency if each synchronous checkpoint adds $80$ ms, contributing $3.2$ seconds per run. Checkpointing every fifth step cuts that to $0.64$ seconds while risking at most four steps of repeated model calls after a crash. The optimum balances repeated-token cost against checkpoint latency: repeat cost grows with step token count, whereas checkpoint cost grows with state size, so long-context agents should checkpoint less often than tool-heavy agents with small state. Own containers let you choose this dial; managed runtimes often fix it, which is a genuine architectural difference rather than a feature-list detail.

### A second workload: repository code review

Consider a code-review agent handling $900$ pull requests per day, mean duration $11$ minutes including model and tool waits, peaking at $3\times$ the daily average rate. Mean arrival rate is $900/86{,}400\approx0.0104$ per second, so Little's law gives about $6.9$ concurrent sessions on average and roughly $21$ at peak. That looks small until each session holds a repository snapshot of $1.8$ GB and a sandbox: peak working set approaches $38$ GB plus per-session CPU for tests, so sandbox density, not session count, sizes the fleet. Sensitivity: if review depth doubles mean duration to $22$ minutes while arrivals stay constant, peak concurrency rises to about $42$ sessions and snapshot storage to $76$ GB, yet model-token spend per review may rise only $40\%$ because much of the extra time is test execution. A runtime priced mainly per session-second then becomes expensive for waiting on compilers, whereas own containers on spot nodes with snapshot caching on local NVMe win. Conversely, halving duration through incremental diffs makes the managed option attractive again because operational overhead dominates the small compute bill.

### Failure shapes worth rehearsing

Approval pauses that outlive credential lifetimes are a classic break: a human approves after six hours, but the delegated token expired after one, so resume must re-authenticate rather than replay stale authority. Streaming interfaces can mask a dead run, delivering heartbeats while no step progresses; require progress timestamps per step, not connection liveness. Sandbox snapshots leak secrets if environment variables or cloned credentials persist into reused images. Version skew matters too: a session created under prompt version $12$ resumed after deployment of version $13$ needs pinned configuration, otherwise its behaviour changes mid-task and traces become incomparable. Managed runtimes also impose maximum session durations and payload sizes that only appear with real repositories, large attachments, or verbose tool outputs.

### Selection rules

- If mean run duration exceeds $5$ minutes or human pauses exceed $15$ minutes, then require durable sessions with pinned configuration before considering a runtime.
- If sandbox working set per session exceeds $2$ GB, then benchmark snapshot restore and local-disk caching; reject runtimes that re-download state on every resume.
- If checkpoint latency adds more than $5\%$ to p95 run duration, then reduce checkpoint frequency or move state to your own store.
- If runs are under $60$ seconds with no approvals, then plain containers are the default and managed session machinery must justify itself.
- If session export cannot be demonstrated in a staging tenant, then treat the runtime as a lock-in decision needing explicit sign-off.

### Sources

- [Amazon Bedrock AgentCore overview](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/what-is-bedrock-agentcore.html)
- [Microsoft Foundry capability reference](https://learn.microsoft.com/en-us/azure/foundry/concepts/capability-reference)

## Cheat sheet

- Runtime = loop + sessions + tools + sandbox + traces + budgets.
- Concurrent sessions = arrival rate x session duration.
- Cap steps/tokens/time per run; cost per task is the unit metric.
- Per-user delegated tool credentials, gateway-mediated.
- Choose per workload; verify young services' current limits.

## Primary sources


- AWS Documentation, Amazon Bedrock AgentCore overview (Harness, Runtime, Gateway, MCP/A2A): https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/what-is-bedrock-agentcore.html
- AWS Documentation, Agentic AI Lens guardrails/evaluations (Bedrock Guardrails, AgentCore Evaluations/Observability): https://docs.aws.amazon.com/wellarchitected/latest/agentic-ai-lens/agentsec04-bp01.html
- Google Cloud Documentation, Gemini Enterprise Agent Platform name changes (Vertex AI -> Agent Platform, Agent Engine -> Agent Runtime, Vertex AI Search -> Agent Search, Vector Search 2.0 -> Agent Retrieval): https://cloud.google.com/gemini-enterprise-agent-platform/vertex-ai-name-changes
- Google Cloud Documentation, Configure Model Armor on a gateway (Agent Gateway guardrails): https://cloud.google.com/gemini-enterprise-agent-platform/govern/configure-model-armor
- Microsoft Learn, Microsoft Foundry capability reference (models, agents, observability, guardrails): https://learn.microsoft.com/en-us/azure/foundry/concepts/capability-reference
- Microsoft Learn, What is Foundry IQ? (Azure AI Search is now Foundry IQ; agentic retrieval): https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/what-is-foundry-iq
- Model Context Protocol, Architecture overview (host/client/server, `server/discover`, deprecations): https://modelcontextprotocol.io/docs/draft/learn/architecture
- Model Context Protocol Blog, The 2026-07-28 Specification (stateless core, MRTR, Tasks extension, CIMD/DCR, deprecations): https://blog.modelcontextprotocol.io/posts/2026-07-28/
- Agent2Agent Protocol Specification (latest released 1.0.0; Agent Card, operations, bindings, task states): https://a2a-protocol.org/dev/specification/
- Agent2Agent Protocol Specification 0.3.0 (legacy method/state names, for migration contrast): https://a2a-protocol.org/v0.3.0/specification/

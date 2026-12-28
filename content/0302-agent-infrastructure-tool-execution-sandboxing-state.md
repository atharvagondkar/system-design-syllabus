---
title: Agent infrastructure: tool execution, sandboxing, state
group: 15 · AI/ML system design
order: 302
---
# Agent infrastructure: tool execution, sandboxing, state

> 15.2 RAG, agents & ML platforms · Priority P1

## Definition

Agent infrastructure is the runtime that lets an LLM pursue multi-step tasks: an orchestration loop (plan, call tools, observe, repeat), tool execution with schemas and permissions, sandboxes for code/file actions, durable state (conversation, task progress, memory), and human-in-the-loop checkpoints for consequential actions. The model proposes; the infrastructure disposes — validating, authorising, executing, logging, and bounding every action.

## Intuition

An agent is a probabilistic program with side effects. Infrastructure's job is to wrap that probabilistic core in deterministic guardrails: typed tool contracts, least-privilege credentials, resource budgets, and audit trails, so autonomy scales without blast radius scaling with it. Design as if the model will eventually request every dangerous action its tools permit — because at scale, it will.

## Diagram

```
[Agent loop] --> [Tool calls] --> [Sandbox: microVM, quotas, allowlist]
      ^  state/checkpoints                 | results as data
      +------------------------------------+
```

## How it works / Formal theory

Loop architecture: context assembly (system prompt, history, retrieved state) → model call with tool definitions → tool-call validation (schema, authorisation, policy) → execution (API calls, code sandbox, browser) → result truncation/summarisation into context → repeat until done, budget exhausted, or human checkpoint. State management separates **working memory** (context window), **task state** (durable checkpoint: steps done, artefacts, pending approvals — survives crashes via workflow engine), and **long-term memory** (vector/structured store with retrieval). Budgets bound the loop:

```
cost per task = sum over steps (model tokens + tool costs); cap steps, tokens, wall time
tool timeout + retry policy per tool; idempotency keys for mutating tools
sandbox: microVM/container, no ambient credentials, egress allowlist,
  CPU/memory/time quotas, ephemeral filesystem, snapshot for reproducibility
approval gate: action risk score >= threshold -> human approve/deny/edit
```

Tool design is API design for a fallible caller: narrow, typed, idempotent where possible, errors returned as structured observations the model can recover from, dry-run/preview modes for destructive operations. Parallel tool calls where independent; sequential where dependent. Observability: full trace tree (model calls, tool inputs/outputs, costs, latency) per task — debugging agents without traces is guesswork. Evaluation: task success rate on benchmark suites, cost per successful task, intervention rate.

## Worked example

Hypothetical: IT-helpdesk agent resolving tickets: tools include search_kb, get_user, reset_password (mutating), create_ticket, run_diagnostic (sandboxed code). Policy: read tools auto-approved; password reset requires identity verification flow plus human approval for privileged accounts; diagnostic code runs in microVM with no network except internal status API allowlist, 30 s cap. Budgets: max 25 steps, 200k tokens, 10 minutes wall per task; exceeding any escalates to human with trace attached. Hypothetical metrics after launch: 55% tickets auto-resolved, median cost $0.40/task vs $6 human handling, approval queue median wait 3 minutes for the 12% gated actions. Failure drill: model loops calling search_kb with paraphrases; step budget and repeated-call detection break the loop and escalate with summary instead of burning tokens indefinitely.

## Comparisons & trade-offs

| Choice | Autonomy | Safety | Complexity | Fits |
| --- | --- | --- | --- | --- |
| Single agent + tools | Medium | Guardrail-dependent | Low | Most products |
| Multi-agent orchestration | High | Harder to bound | High | Decomposable complex tasks |
| Workflow + LLM steps | Bounded | High | Medium | Regulated processes |
| Code-execution sandbox | High flexibility | Isolation-critical | Medium | Data analysis, automation |
| Human-approval gates | Reduced | Highest | UX/queue design | Irreversible actions |

## Failure modes & traps

- **Prompt injection via tool outputs**: retrieved documents/web pages instructing the agent to exfiltrate or misuse tools; treat tool output as data, enforce policy outside the model.
- **Ambient credentials**: agent holding broad API keys; scope per-tool, per-task, short-lived tokens.
- **Irreversible actions without gates**: deletes, payments, sends; risk-tier tools and require approval/preview.
- **Loop/cost runaway**: no step/token/time budgets; repeated identical calls undetected.
- **State loss on crash**: long tasks restarting from zero or repeating side effects; durable checkpoints plus idempotent tools.
- **Context blowup**: raw tool outputs (logs, web pages) flooding context; truncate, summarise, store artefacts externally with references.
- **Silent tool failure**: errors swallowed, model hallucinates success; structured error observations and verification steps.

## Interview follow-ups

**Q: How do you sandbox agent code execution?** A: MicroVM/container per session, no ambient credentials, egress allowlist, resource quotas, ephemeral FS; results returned as data, never trusted as instructions.
**Q: Human-in-the-loop design?** A: Risk-tier actions; approve/deny/edit UX with full context and trace; approval latency budgeted; auto-approve low-risk with audit.
**Q: Agent state across days?** A: Durable workflow state + long-term memory store; context reassembled per step; checkpoints after each side effect.
**Q: Preventing prompt-injection damage?** A: Policy enforcement outside model, least-privilege tools, output-as-data discipline, approval gates on consequential actions regardless of model confidence.
**Q: Evaluating agent quality?** A: Task success on representative suites, cost/success, intervention rate, trace-based failure taxonomy; regression on every model/prompt/tool change.

## Operational notes

Agent releases need the same rigour as model releases: versioned prompts, tool schemas, and policies; benchmark task suites run before deployment; canary cohorts with intervention-rate monitoring. Tool changes are breaking-change candidates — a renamed parameter can collapse task success — so contract tests should exercise every tool through the agent loop, not only unit-test the tool itself. Rollback must cover prompt, tools, and policy as one bundle.

## Deep dive — derivations, edge cases and decision rules

### Concurrency is bought with sandbox memory
Agent capacity is rarely bounded by model tokens alone. Each active task alternates between waiting for the model, waiting for tools, and executing code. Little's law, $L=\lambda W$, converts task arrival rate $\lambda$ and mean task duration $W$ into concurrent tasks $L$. Sandbox fleet size follows from the fraction of duration spent executing, $f$, plus headroom for bursts:

$$C=\frac{\lambda W f}{u},\qquad \text{RAM}\approx C \times m_{\text{sandbox}}$$

where $u$ is target utilisation and $m_{\text{sandbox}}$ resident memory per sandbox. Context growth creates a second quadratic pressure: if step $i$ appends $t$ tokens of tool output and the full history is resent, cumulative input tokens over $n$ steps scale as $O(n^2 t)$ unless summarisation or artefact references truncate history. Thus a $40$-step task can cost far more than twice a $20$-step task even when each observation looks small. Checkpoint size matters too: serialising full state after every step costs $nS$ bytes of writes for state size $S$, so delta checkpoints or copy-on-write snapshots become necessary once $S$ reaches tens of megabytes.

### Research agent fleet, varying step count
Suppose a hypothetical research agent receives $20$ tasks/minute, each lasting $6$ minutes on average. Concurrency is $L=(20/60)\times360=120$ active tasks. Code execution occupies $f=0.25$ of elapsed time, and sandboxes run at $u=0.7$ target utilisation, so $C=120\times0.25/0.7\approx43$ sandbox slots. At $1.5$ GB resident each, that is about $64$ GB of sandbox RAM, before page cache. Now vary behaviour rather than traffic: if weaker tool design raises mean steps from $18$ to $30$ and duration from $6$ to $10$ minutes, concurrency becomes $200$, sandbox slots rise to $71$, and RAM to roughly $107$ GB. Token cost worsens faster. With $1{,}200$ new tokens per step resent in history, cumulative history tokens approximate $t n(n-1)/2$: about $184$k at $n=18$ versus $522$k at $n=30$, a $2.8\times$ increase for a $1.67\times$ step increase. Summarising observations to $300$ tokens cuts the latter figure to about $130$k.

### Failures that escape a tidy loop diagram
A sandbox with network egress can be turned into a credential oracle if it can reach cloud metadata endpoints, even when direct internet access is blocked. Tool retries are hazardous when the first attempt succeeded but its response was lost; without idempotency keys, a payment or email repeats. Human approval introduces stale-state risk: by the time a reviewer approves, prices, inventory, or permissions may have changed, so approval should bind to a hash of the exact action and its preconditions. Parallel tool calls can race on shared state, for example two edits to one document based on the same version. Long tasks also suffer context poisoning, where an early false observation is summarised into memory and thereafter treated as established fact. Finally, sandbox snapshots retained for reproducibility may contain secrets typed by users, making retention a security decision.

### Rules for autonomy, isolation, and budgets
If a tool can move money, delete data, or contact outsiders, then require either human approval or a pre-authorised policy envelope with amount and recipient limits. If code is model-written, then run it without ambient credentials, with egress denied by default, and with CPU, memory, process, and wall-clock quotas. If cumulative history tokens exceed $60\%$ of the context window, then summarise observations and store raw artefacts externally before continuing. If the same tool is called three times with semantically identical arguments and no state change, then stop and escalate rather than spending the remaining step budget. If approval wait exceeds the validity window of the underlying quote or reservation, then re-fetch state and request approval again. If sandbox startup p95 exceeds $10\%$ of median task duration, then use warm pools, but only with verified clean-state reset between tenants.

### Sources
- [Firecracker microVMs](https://firecracker-microvm.github.io/)
- [gVisor documentation](https://gvisor.dev/docs/)

## Cheat sheet

- Model proposes, infrastructure authorises/executes/logs; policy lives outside the model.
- Typed, narrow, idempotent tools; structured errors as observations.
- Budgets: steps, tokens, wall time, cost — with escalation paths.
- Sandbox code: microVM, egress allowlist, quotas, no ambient credentials.
- Durable task state and traces; context is working memory only.
- Risk-tier actions; human approval for irreversible/high-impact steps.

---
title: Agent harness architecture: loop, tools, context, policy, state
group: 17 · Latest AI systems design
order: 355
---
# Agent harness architecture: loop, tools, context, policy, state

> 17.3 Agent harness, context & memory engineering · Priority P0

## Definition

An **agent harness** is the software around the model that turns a stateless text predictor into a working agent: the loop that calls the model, executes its tool requests, feeds results back, manages the context window, enforces policy and budgets, persists state, and decides when to stop. The model proposes; the harness disposes. Two products using the same model differ mostly in harness quality — which is why "the model got smarter" and "the agent got better" are separate claims, and why harness engineering is a distinct discipline from prompt writing.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| user task          |     | harness loop       |     | policy + state     |
|                    | --> | (model+tools)      | --> | store              |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- observe -> next step ----+
```

## Intuition

A useful decomposition: **loop, tools, context, policy, state**. The loop is the control flow (call model → parse actions → execute → append observations → repeat until done or capped). Tools are the agent's hands, with schemas and a runtime. Context is everything the model sees, assembled fresh each turn under a token budget. Policy is what the agent may not do, enforced outside the model. State is what survives across turns and sessions. If you can draw those five boxes and say what lives in each, you can reason about any agent product — and locate any failure in exactly one box.

## How it works

**Loop.** Each iteration: assemble context, call the model, interpret output as final answer, tool calls, or handoff; execute tool calls (parallel where independent); append results; check termination — task complete, step cap, budget cap, deadline, human interrupt, or no-progress detection. The loop must handle malformed model output, tool errors as observations the model can react to, and streaming to the UI.

**Tools.** Registry of named tools with JSON Schemas, descriptions written for the model, permission tiers, and a runtime handling validation, timeouts, retries, and result shaping. Tool count is a context and confusion budget: dozens of tools degrade selection accuracy, so harnesses increasingly load tools progressively or namespace them.

**Context.** System prompt, instructions, conversation, tool results, retrieved material, memory — assembled per turn with budgeting, ordering, and compaction when the window fills. Context assembly is where most "model quality" problems actually live.

**Policy.** Allowlists for tools and domains, approval gates for irreversible actions, input/output guardrails, budget ceilings, sandboxing. Policy is code, not prompt text: a model instructed not to delete files will eventually be talked into it; a harness that cannot execute deletions will not.

**State.** Session history, task state, files, memory tiers, checkpoints for resume. State design decides whether a crashed or paused run can continue and what the agent remembers tomorrow.

```
while not done and steps < cap and spent < budget:
    ctx = assemble(system, instructions, history, tool_results, memory)  # budgeted
    out = model(ctx, tools=registry.visible(policy))
    if out is final: break
    results = tool_runtime.execute(out.tool_calls)  # validated, timed, shaped
    history += out + results; checkpoint(state)
```

Cross-cutting: tracing (every model call, tool call, token count, latency), evals against the harness as a whole, and versioning of prompts/tools/models together, because behaviour is a product of all three.

## Worked example

Hypothetical: a coding agent fails a task — it edits the wrong file and declares success. Diagnosis by box: loop fine; tools fine; context — the file it needed was compacted out of history, so it guessed; policy — no test-run required before "done"; state — fine. Fixes: context assembly pins the task specification and recently edited files against compaction, and policy adds a verification gate: the loop cannot terminate as "success" until the test tool has run green after the last edit. Same model, materially better agent. Hypothetical token arithmetic: if context assembly trims tool results from an average 4,000 tokens to 800 shaped tokens, a 30-step run saves roughly 96k input tokens of re-reading — harness work paying for itself.

## Comparisons & trade-offs

| Harness style | Loop control | Strength | Weakness |
|---|---|---|---|
| Minimal ReAct loop | Model decides each step | Flexible, quick to build | Unbounded cost, weak guarantees |
| Workflow/graph harness | Code defines nodes/edges, model fills nodes | Predictable, testable, auditable | Rigid; paths must be anticipated |
| Coding-agent harness (Claude Code style) | Model loop + rich tools + permissions | Powerful general work | Sandbox/permission design is critical |
| Multi-agent harness | Orchestrator + subagent loops | Parallelism, context isolation | Coordination failure modes |
| Deterministic app + LLM calls | No agent loop | Reliability, cost control | No autonomous adaptation |

## Failure modes & traps

- **Policy in the prompt:** instructions are advisory; enforcement must be in code paths the model cannot talk its way around.
- **No termination discipline:** missing step/budget/deadline caps turns one confused run into an invoice and a hung session.
- **Context as append-only dump:** history grows until the window truncates the instructions; assembly needs budgeting and compaction.
- **Tool results unshaped:** a 50k-token log dump evicts everything useful; shape, truncate, and summarise results.
- **Untraced runs:** without per-step traces, failures are anecdotes, not debuggable events.
- **Versioning model only:** prompt or tool changes silently alter behaviour; version and eval the whole harness configuration.

## Interview follow-ups

**Q: Model versus harness — where does agent quality come from?** A: Both, but harness decides what the model sees, what it can do, and when it must stop; identical models in different harnesses perform very differently.

**Q: What are the five harness components?** A: Loop, tools, context assembly, policy enforcement, and state persistence — plus tracing/evals across all of them.

**Q: When is a workflow graph better than a free loop?** A: When paths are known and predictability/audit matter more than adaptation — regulated processes, fixed pipelines with LLM judgement nodes.

**Q: How do you stop runaway runs?** A: Step, token, dollar, and deadline caps in the loop, no-progress detection, and human interrupt — all enforced by the harness.

**Q: How do you eval a harness change?** A: Fixed task suite run end-to-end, scoring success, cost, and latency; change one component at a time, version everything.

## Deep dive — derivations, edge cases and decision rules

### The harness as a cost and latency budget

Each loop iteration re-sends assembled context, so run cost is a sum over steps, not a per-step constant. If context grows by $g$ tokens per step from a base $C_0$, input tokens over $n$ steps are

$$\sum_{t=1}^{n} (C_0 + g t) = n C_0 + g \frac{n(n+1)}{2}$$

The quadratic term is the harness's fault or credit: result shaping, compaction, and tool-definition disclosure all act on $g$ and $C_0$. With $C_0 = 8$k, $g = 1.5$k, and $n = 40$, input totals about $320\text{k} + 1.23\text{M} \approx 1.55$M tokens — growth contributes four fifths. Halving $g$ through shaping saves more than any plausible prompt shortening. Latency decomposes similarly: step time is model time plus tool time plus assembly, and only tool time parallelises within a step. If tools take 60% of step latency and three independent calls run concurrently, step latency falls by up to 40%; if calls are dependent, the same harness change buys nothing, which is why dependency declaration belongs in tool metadata.

Policy gates have a throughput price expressible the same way. A gate that falsely blocks 2% of legitimate actions, each requiring a human glance averaging 3 minutes, converts 1,000 daily actions into an hour of review labour. Gate design is therefore a precision problem: block rarely and accurately, or the organisation routes around the gate.

### Second example: data-pipeline operations agent

Hypothetical: an agent monitors and repairs data pipelines, averaging 28 steps per incident. Base context is 10k tokens (instructions, tool definitions for 34 tools, runbook index); unshaped tool results add about 2.2k tokens per step. Input per incident is roughly $28 \times 10\text{k} + 2.2\text{k} \times 406 \approx 1.17$M tokens. The harness team makes three changes: progressive tool disclosure cuts base context to 6k, result shaping caps additions at 700 tokens per step, and a verification gate requires a freshness check before declaring an incident resolved. Input falls to about $168\text{k} + 284\text{k} \approx 452$k tokens, a 61% reduction, while resolution quality rises because the gate catches premature "fixed" declarations.

Sensitivity: if incidents lengthen to 60 steps (a harder failure mix), unshaped input balloons to about 4.6M tokens while the shaped harness stays near 1.6M — shaping value grows quadratically with run length. If instead tool count doubles to 68 without disclosure, base context rises by roughly 6k and every incident pays $28 \times 6\text{k} = 168$k extra tokens for tools mostly unused. The counterfactuals point the same way: harness parameters, not model choice, dominate unit economics at scale.

### Edge cases by component

- **Loop:** model emits a final answer and a tool call in the same turn; the harness needs a defined precedence, usually execute tools and continue.
- **Tools:** two tools with near-identical descriptions cause systematic mis-selection that looks like model error; rename and differentiate before retraining anything.
- **Context:** retrieved runbook contradicts current system state; label sources with timestamps so recency can win explicitly.
- **Policy:** approval gate times out at 2 a.m.; define whether timeout means deny, escalate, or proceed for each action class in advance.
- **State:** two sessions for the same incident run concurrently and both repair; state needs ownership or merge rules, not last-writer-wins.

### Decision rules

- If growth term $g n^2/2$ exceeds base term $n C_0$, then prioritise shaping and compaction over prompt trimming.
- If visible tools exceed about 30, then implement progressive disclosure or namespacing and measure selection accuracy before and after.
- If a policy gate's false-block rate exceeds 5% of gated actions, then narrow its trigger conditions; review fatigue will defeat it otherwise.
- If step latency is tool-dominated and calls are independent, then parallelise; if model-dominated, reduce context or model tier for routine steps.
- If a failure cannot be assigned to exactly one of loop, tools, context, policy, or state, then tracing is insufficient and fixing that precedes other work.

### Sources

- [Anthropic guide to building effective agents](https://www.anthropic.com/engineering/building-effective-agents)
- [OpenAI Agents SDK — Running agents](https://openai.github.io/openai-agents-python/running_agents/)

## Cheat sheet

- Harness = loop + tools + context + policy + state; model proposes, harness disposes.
- Policy in code, never only in prompt text.
- Context assembly and tool-result shaping drive much of perceived model quality.
- Termination: done, step cap, budget, deadline, interrupt, no-progress.
- Verification gates before "success" for consequential tasks.
- Trace every step; version prompt + tools + model together.

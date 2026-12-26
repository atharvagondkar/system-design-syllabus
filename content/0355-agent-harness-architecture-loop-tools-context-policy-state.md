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

## Cheat sheet

- Harness = loop + tools + context + policy + state; model proposes, harness disposes.
- Policy in code, never only in prompt text.
- Context assembly and tool-result shaping drive much of perceived model quality.
- Termination: done, step cap, budget, deadline, interrupt, no-progress.
- Verification gates before "success" for consequential tasks.
- Trace every step; version prompt + tools + model together.

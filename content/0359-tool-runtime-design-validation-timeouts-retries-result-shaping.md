---
title: Tool runtime design: validation, timeouts, retries, result shaping
group: 17 · Latest AI systems design
order: 359
---
# Tool runtime design: validation, timeouts, retries, result shaping

> 17.3 Agent harness, context & memory engineering · Priority P0

## Definition

The **tool runtime** is the harness component that executes model-requested tool calls safely and usefully: validating arguments against schemas, enforcing permissions, applying timeouts and retries, running calls in parallel where independent, and **shaping results** — truncating, filtering, and formatting outputs — before they enter the context. It is the boundary between the model's intentions and real systems, and therefore where reliability, security, and cost are actually controlled.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| model tool call    |     | validate/timeout/r |     | tool execution     |
|                    | --> | etry               | --> |                    |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- shape result for model ----+
```

## Intuition

The model emits a JSON blob saying "call `search` with these arguments". Everything after that is engineering: Are the arguments valid? Is this agent allowed to call this tool with these values? How long may it take? If it fails, retry or report? The result is 80,000 tokens of logs — what slice does the model actually need? A weak runtime passes raw reality into the context and raw model output into production systems; a strong runtime mediates both directions.

## How it works

**Validation.** Arguments checked against the tool's JSON Schema before execution: types, required fields, ranges, enums, string patterns. Invalid calls return a structured error observation the model can correct — validation failures are feedback, not crashes. Beyond schema, semantic validation: does this customer ID belong to the caller's tenant? Is this file path inside the workspace? Schema-valid but unauthorised is the dangerous category.

**Permissions.** Per-agent, per-tool allowlists; argument-level policy (read-only queries only, no external email domains); approval gates for irreversible actions. Enforced in the runtime, invisible to model persuasion.

**Timeouts and retries.** Every tool gets a deadline; the run gets an overall deadline, and tool timeouts nest inside it. Retries only for idempotent operations, with exponential backoff and jitter, bounded attempts, and circuit breakers for failing dependencies. Non-idempotent tools get idempotency keys or no retries.

**Parallelism.** Independent calls in one model turn execute concurrently; the runtime must detect dependencies (a call needing another's output waits) and cap concurrency per tool and per tenant.

**Result shaping.** The highest-leverage, most neglected piece: truncate long outputs head+tail with an explicit truncation marker, extract relevant fields from JSON, summarise logs to error lines, paginate lists, and include pointers ("full output stored at ref X, request slices if needed"). Errors are shaped too: a concise, actionable error message beats a stack trace dump.

```
validate(args, schema) -> authorise(agent, tool, args) -> execute(timeout, idempotency_key)
  -> shape(result, token_budget) -> observation for model (+ archive raw result)
retry only if idempotent; backoff = base * 2^attempt + jitter; circuit-break on repeated failure
```

**Observability:** log every call — tool, arguments (redacted), latency, result size, success — for tracing, cost accounting, and eval.

## Worked example

Hypothetical: an operations agent queries logs. Raw tool result: 60,000 tokens. Shaped: first 20 lines, last 20 lines, all 14 error lines with timestamps, and a count summary — about 900 tokens, with the full log archived under a reference the agent can slice further. Across a 25-step run with 10 such calls, shaping saves roughly 590k tokens of context re-reading and keeps the window usable. Retry policy example: the metrics API times out; it is a read, so retry twice with 1s/2s backoff plus jitter. The "restart service" tool is not idempotent in effect, so no automatic retry — on timeout, the runtime reports ambiguity and the agent must check service state before deciding. Hypothetical, but representative of production runtime rules.

## Comparisons & trade-offs

| Runtime choice | Benefit | Cost/risk |
|---|---|---|
| Strict schema + semantic validation | Catches malformed and unauthorised calls early | Schema maintenance; false rejections |
| Return errors as observations | Model self-corrects | Extra turns; loops if error unclear |
| Aggressive result shaping | Context and cost savings | Shaping may drop the needed detail |
| Raw results to model | Nothing hidden | Window eviction, distraction, cost |
| Automatic retries (idempotent only) | Transient fault tolerance | Retry storms without backoff/breakers |
| Parallel tool execution | Latency reduction | Dependency and ordering bugs |

## Failure modes & traps

- **Schema-valid, semantically wrong:** valid JSON naming another tenant's resource; authorisation must check argument values, not just shapes.
- **Retrying side effects:** a timed-out "send payment" retried blindly double-pays; idempotency keys or state checks first.
- **Result flooding:** one verbose tool evicts the task from context; per-tool result token budgets.
- **Opaque errors:** "tool failed" gives the model nothing to correct; structured, actionable error observations.
- **No timeouts:** a hung tool hangs the run and holds budget; deadlines at tool and run level.
- **Unbounded parallelism:** 50 concurrent calls hammer a dependency; concurrency caps and rate limits per tool.

## Interview follow-ups

**Q: What does result shaping buy you?** A: Context longevity and cost: shaped results keep runs inside the window and focused, with raw output archived behind references for drill-down.

**Q: Which tools get retries?** A: Idempotent reads and key-protected writes, with backoff, jitter, attempt caps, and circuit breakers; ambiguous side effects get state checks, not retries.

**Q: Validation beyond JSON Schema?** A: Semantic authorisation — tenant ownership, path containment, value ranges, policy on argument content — enforced in the runtime.

**Q: How do you parallelise tool calls safely?** A: Execute independent calls from one turn concurrently with caps; sequence calls with data dependencies; preserve result-to-call correlation.

**Q: How are tool errors surfaced to the model?** A: As structured observations with error class and corrective hint, so the model can fix arguments or choose another path.

## Cheat sheet

- Runtime mediates both directions: validate/authorise requests, shape results.
- Schema + semantic validation; permissions in code, not prompt.
- Timeouts nested: tool deadline inside run deadline.
- Retries: idempotent only, backoff + jitter, circuit breakers.
- Shape results to a token budget; archive raw behind references.
- Log every call for tracing, cost, and eval.

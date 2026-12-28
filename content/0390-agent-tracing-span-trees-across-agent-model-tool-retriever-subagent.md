---
title: Agent tracing: span trees across agent, model, tool, retriever, subagent
group: 17 · Latest AI systems design
order: 390
---
# Agent tracing: span trees across agent, model, tool, retriever, subagent

## Definition
Agent tracing is recording a structured, hierarchical trace of everything an agent does to complete a task: a tree of spans where each span is a timed operation — agent run, model call, tool execution, retrieval, subagent delegation, guardrail check, human approval — with attributes (model, tokens, cost, arguments, results, errors) and parent-child relationships. It is distributed tracing (as in OpenTelemetry) adapted to non-deterministic, LLM-driven control flow.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| agent run          |     | span tree (model/t |     | trace store        |
|                    | --> | ool/subagent)      | --> |                    |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- debug / eval ----+
```

## Intuition
Logs tell you what happened in order; a span tree tells you what caused what, where time and money went, and which branch of a multi-agent system produced the bad output. When an agent takes 40 steps and fails, the trace is the difference between debugging and guessing. It is also the raw material for evals, cost accounting and incident forensics.

## How it works / Formal theory
Model: a trace has a trace_id; spans have span_id, parent_span_id, name, start/end timestamps, status, and attributes/events. The root span is the task/run. Children: planning/model calls, tool calls, retriever queries, subagent runs (each with their own subtree), memory reads/writes, guardrail evaluations. Context propagation carries trace_id across process and service boundaries — including into subagents and tool servers — via headers/metadata, so one user request yields one tree even across machines.

Span attributes that matter: model name/version, prompt template version, input/output token counts, cached tokens, temperature, tool name and argument hash (or redacted args), retrieval query, documents returned with scores, retry count, error type, cost estimate, user/tenant id (hashed), and outcome labels added later (judge scores, user feedback) attached to the root or relevant span.

Derived analytics: critical path (longest chain determining latency), token/cost rollup per subtree, fan-out width, depth, loop detection (repeated identical tool spans), error origin vs propagation. Sampling and storage are first-class design concerns: full-fidelity traces with prompts are large and sensitive, so tiered retention (metadata long, payloads short) and tail-based sampling (keep errors, slow, expensive, low-quality traces) are standard.

```
trace_id: t-9f2
└─ agent.run (task, outcome=success, cost=$0.14, 38s)
   ├─ llm.call (model, in=8.2k tok, out=410, 3.1s)
   ├─ retriever.search (query, k=8, top_score=0.81, 0.4s)
   ├─ tool.call get_order (args_hash, status=ok, 0.8s)
   ├─ subagent.run researcher (cost=$0.05)
   │   ├─ llm.call ...
   │   └─ tool.call web_search ...
   └─ guardrail.check (policy=v12, decision=allow)
```

Instrumentation approach: auto-instrument model/tool clients via SDK wrappers or framework callbacks; add manual spans for business-meaningful steps; ensure span creation never breaks the agent (fail-open, async export). Clock skew across services makes wall-clock ordering approximate; rely on parentage, not timestamps, for causality.

## Worked example
Hypothetical: a research agent's p95 latency doubles after a release. Trace analysis of 500 slow traces shows the critical path runs through a subagent that now makes 3x more web-search tool calls, each returning larger payloads that inflate the next model call's input tokens. Cost per task is up 61%, concentrated in that subtree. Root cause: a prompt change removed the "stop when you have 3 corroborating sources" instruction. Fix restored, plus a per-subagent tool-call budget enforced by the harness. The same traces, sampled into an eval dataset, become regression cases for step-count efficiency. Without span trees, the team would have seen only "latency up, cost up" with no attribution.

## Comparisons & trade-offs
| Approach | Structure | Query power | Overhead | Weakness |
|---|---|---|---|---|
| Plain logs | Flat text | Grep | Low | No causality or rollups |
| Span traces (OTel-style) | Tree | Rich analytics | Low–medium | Instrumentation effort |
| Full session recording | Replay | Visual debugging | High storage | Privacy, scale |
| Metrics only | Aggregates | Dashboards/alerts | Low | No per-task forensics |

## Failure modes & traps
- Broken context propagation into subagents/tools: orphan spans that cannot be attributed to a task.
- Recording raw prompts/tool args with PII and secrets into a broadly accessible trace store.
- Synchronous trace export adding latency or failing the request when the collector is down.
- Span explosion from per-token or per-chunk spans drowning signal and budget.
- Attributes missing versions (prompt/model/harness), making traces useless for regression attribution.
- Sampling uniformly at 1% and then having no traces for the rare failure class under investigation.

## Interview follow-ups
**Q: What spans do you create for an agent?** A: Root run, model calls, tool calls, retrievals, subagent runs, guardrails, approvals, memory ops — each with version, token, cost and status attributes.
**Q: How do traces connect across services?** A: Trace context propagation (W3C traceparent-style) through headers and tool/subagent invocation metadata.
**Q: Trace volume is huge — strategy?** A: Head sampling for routine successes, tail sampling to keep errors/slow/expensive/low-score traces, payload tiering and redaction.
**Q: Traces vs evals relationship?** A: Traces are the source: sampled production traces become eval cases; eval runs emit traces for failure analysis.
**Q: Debugging a wrong answer with a trace?** A: Walk the tree: retrieval quality, tool results, model inputs at each step, subagent outputs — find the first span where reality diverged from expectation.

## Deep dive — derivations, edge cases and decision rules

### Trace volume is spans multiplied by payload discipline

If a system handles $Q$ tasks daily, each producing $s$ spans with average stored size $b$ bytes, daily trace volume is

$$
V=Qsb.
$$

The equation looks trivial, yet each factor is a design lever. Span explosion raises $s$; prompt and tool-result capture raises $b$; sampling reduces effective $Q$ for retained traces. Tail sampling changes the retained mix rather than merely shrinking volume: keeping all errors and $1\%$ of successes preserves rare failures while discarding routine volume. Critical-path latency is not the sum of span durations when branches run in parallel. For a directed acyclic graph of spans, latency is the maximum path sum, so optimising a non-critical branch does not improve user-visible delay. Cost rollups behave differently: total cost sums across all branches, including parallel subagents whose work may be discarded. A trace system must therefore support both path queries for latency and subtree sums for cost. Cardinality is the hidden capacity constraint. Attributes such as raw user identifiers, full queries or document identifiers create unbounded label combinations in metrics derived from spans, even when trace storage itself can hold them.

### Incident-response agents and retention economics

Consider a hypothetical incident-response platform running 120,000 agent tasks daily. Each task emits 85 spans averaging 2.4 KB of metadata, giving $120{,}000\times85\times2.4$ KB $\approx24.5$ GB daily before payloads. Capturing prompts and tool outputs at an average 18 KB per model or tool span, across 30 such spans, adds about $64.8$ GB daily. Thirty days of full capture approaches $2.7$ TB, manageable as storage but risky as a privacy and access-control surface. Sensitivity to span count is linear and unforgiving: instrumenting every retrieved chunk as a span could raise $s$ from 85 to 400, multiplying metadata volume by $4.7\times$ while adding little diagnostic value beyond a retriever span with chunk identifiers as events. A tiered policy keeps metadata for 90 days, payloads for 7 days, and tail-samples payload retention for errors, slow tasks and high-cost tasks beyond that window. If errors are $2\%$ of tasks and slow or expensive tasks add another $3\%$, long-term payload volume falls by roughly $95\%$ while preserving the traces most likely to be investigated. The trade-off is that a subtle quality regression in ordinary successes may lack payloads after a week, so sampled success payloads and judge scores must be retained as a control set.

### Trace integrity failures

Broken context propagation creates orphan subagent spans that look like independent tasks, inflating task counts and hiding cost attribution. Clock skew can make child spans appear to start before parents, confusing timeline views even when parentage is correct. Retries may reuse span identifiers or create siblings without attempt numbers, making loop detection unreliable. Redaction applied only at export can leave secrets in collector buffers or dead-letter queues. Sampling decisions made at trace start cannot know that a task will become expensive, hence the need for tail-based retention. Attribute inconsistency, such as model names with and without version suffixes, fragments dashboards. Finally, traces can become an attractive target because they aggregate prompts, tool arguments and outcomes across users; access should be narrower than ordinary application logs.

### Instrumentation rules

- If average spans per task exceed 150, then audit span granularity before increasing trace-store capacity.
- If payload capture would retain sensitive text beyond seven days, then require tail-sampling justification and stricter access control.
- If orphan spans exceed $0.5\%$ of subagent spans, then treat context propagation as a release-blocking defect.
- If a branch is not on the critical path, then do not claim latency improvement from optimising it.
- If an attribute has unbounded cardinality, then store it on spans for lookup but exclude it from metric labels.

### Sources
- [OpenTelemetry trace specification](https://opentelemetry.io/docs/specs/otel/trace/)
- [W3C Trace Context](https://www.w3.org/TR/trace-context/)

## Cheat sheet
- Span tree: root task → model/tool/retriever/subagent/guardrail spans with parentage.
- Attributes: versions, tokens, cost, status, args hash, scores; outcome labels attached later.
- Propagate trace context across every boundary; causality from parentage, not clocks.
- Tail-sample errors/slow/expensive; tier payload retention; redact PII.
- Traces power debugging, cost attribution, eval mining and forensics.

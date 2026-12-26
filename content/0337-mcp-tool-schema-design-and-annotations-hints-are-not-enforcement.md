---
title: MCP tool schema design and annotations (hints are not enforcement)
group: 17 · Latest AI systems design
order: 337
---
# MCP tool schema design and annotations (hints are not enforcement)

## Definition
MCP tool schema design is the craft of defining tools a model can select and call correctly: clear names and descriptions, typed JSON Schema inputs with constraints, structured outputs, and annotations (read-only, destructive, idempotent, open-world hints) that hosts use for consent and policy decisions. The governing principle is in this topic's title: annotations are hints, not enforcement — a server claiming readOnlyHint does not make a tool safe; hosts and servers must enforce authorisation, validation, and sandboxing regardless of declared hints.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| model selects tool |     | typed JSON Schema  |     | server validation  |
|                    | --> |                    | --> | + authz            |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- structured result / error ----+
```

## Intuition
A tool schema is a user interface whose user is a language model. Ambiguous names, overlapping tools, and free-text parameters produce mis-selection and malformed calls the way a confusing form produces bad data. Good design narrows choices: few tools per server, each doing one thing, parameters typed and constrained, errors that teach the model how to retry. Annotations help the host decide when to ask the human — but trust comes from enforcement, not labels.

## How it works / Formal theory
Naming/description: verb-object names (search_documents, create_ticket), descriptions stating when to use and when not to, side effects, and cost/latency expectations. Avoid near-duplicate tools differing only by a flag the model must guess. Input schema: JSON Schema with types, enums instead of free strings where the domain is closed, required vs optional with sensible defaults, numeric bounds, string patterns/formats, and descriptions per property with examples. Strict validation server-side: reject unknown properties where feasible, coerce nothing silently, return actionable errors.

Output design: structured content for machine use plus concise text for the model; paginate large results with cursors and total counts; truncate with explicit markers and a way to fetch more; stable field names across versions. Error taxonomy: validation errors (model can fix arguments), not-found, permission denied, rate limited (with retry guidance), upstream failure — each returned as tool error content the model can reason about, not opaque protocol failures.

Annotations: readOnlyHint, destructiveHint, idempotentHint, openWorldHint (interacts with external entities). Hosts use them for consent UX and auto-approval policy, but a malicious/buggy server can lie, so enforcement layers — authorisation, allowlists, sandboxing, dry-run modes — decide actual safety. Versioning: additive changes (new optional fields) are safe; renaming/removing fields or changing semantics breaks hosts/models; version tools or servers explicitly and test with model-in-the-loop evals measuring selection and argument accuracy.

```
good: search_tickets(query: string, status: enum[open,pending,closed],
                     limit: int 1..100 = 20, cursor?: string)
      -> { tickets: [...], next_cursor, total }
bad:  do_action(action: string, params: object)  // untyped, unselectable
hints: readOnlyHint=true  (host may auto-approve; server still authorises)
```

Tool count discipline: selection accuracy drops as similar tools multiply; split servers by domain, use tool search/deferred loading at gateway/host level, and evaluate with realistic prompts.

## Worked example
Hypothetical: a CRM server initially exposes one generic `crm_operation` tool; model argument errors run at 18% and destructive updates happen without clear consent. Redesign: `search_accounts` (read-only hint, enum filters, paginated), `get_account`, `update_account_stage` (destructive hint, idempotent by design via expected-version field), `create_note`. Descriptions include negative guidance ("do not use search_accounts to fetch one known account; use get_account"). Server validates stage transitions against a state machine regardless of hints; host auto-approves reads, prompts on updates. Argument error rate falls to 3% in eval, and consent prompts become meaningful because they are rare and specific.

Schema evolution interacts with model behaviour in ways ordinary API versioning does not: renaming a parameter or tightening an enum changes what the model generates, so regression evals should replay representative prompts against the new schema before rollout. Descriptions are effectively prompts and belong in code review with the same care — a description that over-promises capability invites misuse, and one containing instructional language aimed at the model ('always call this first') is a governance red flag in shared registries. Where tools wrap dangerous operations, dry-run or preview modes and two-step confirm tokens give the host a safe path that annotations alone cannot provide.

## Comparisons & trade-offs
| Design choice | Benefit | Cost / caveat |
|---|---|---|
| Few single-purpose tools | selection accuracy, consent clarity | more tools to maintain |
| One generic tool + action enum | small catalogue | argument errors, weak validation |
| Enums/bounds in schema | fewer invalid calls | schema updates when domain grows |
| Structured output + text | model + programmatic use | duplication, size |
| Pagination with cursors | bounded context | multi-call workflows |
| Annotations for consent UX | fewer, better prompts | hints can lie; enforce anyway |
| Idempotency keys / expected-version | safe retries | client/model must supply them |

## Failure modes & traps
Trusting readOnlyHint to skip authorisation or sandboxing. Descriptions written as marketing copy instead of selection guidance. Free-text parameters where enums exist. Returning 5 MB of JSON into context without pagination/truncation. Errors like "failed" with no corrective information, causing model retry loops. Breaking schema changes shipped silently. Tools whose side effects exceed their description (a "search" that also logs consent or mutates state).

## Interview follow-ups
**Q: Annotations say read-only — auto-approve?** A: Only within policy that also checks server trust and enforces authorisation server-side; hints inform UX, not security.
**Q: Model keeps choosing the wrong tool?** A: Sharpen names/descriptions with negative guidance, merge or split overlapping tools, evaluate selection accuracy offline.
**Q: Large result sets?** A: Pagination, summaries with drill-down tools, truncation markers; never flood context.
**Q: Safe retries for write tools?** A: Idempotency keys or expected-version checks; mark idempotentHint truthfully.
**Q: Version a tool schema?** A: Additive first; breaking changes get new tool/server version with migration window.

## Cheat sheet
- Tools are UIs for models: verb-object names, when/when-not descriptions.
- Typed, constrained inputs: enums, bounds, defaults; validate server-side.
- Structured, paginated outputs; actionable error taxonomy.
- Annotations are hints for consent UX — enforcement is authorisation + sandbox.
- Measure selection/argument accuracy with model-in-the-loop evals.

## Primary sources


- Model Context Protocol, Architecture overview (host/client/server, `server/discover`, deprecations): https://modelcontextprotocol.io/docs/draft/learn/architecture
- Model Context Protocol Blog, The 2026-07-28 Specification (stateless core, MRTR, Tasks extension, CIMD/DCR, deprecations): https://blog.modelcontextprotocol.io/posts/2026-07-28/

---
title: MCP architecture: host, client, server, tools, resources, prompts
group: 17 · Latest AI systems design
order: 331
---
# MCP architecture: host, client, server, tools, resources, prompts

## Definition
The Model Context Protocol (MCP) is a client-server protocol, built on JSON-RPC 2.0, that standardises how an AI application (the host) connects a model to external tools, data, and prompt templates. The host is the user-facing application containing the model and conversation; it creates one client per server connection; each server exposes capabilities: tools (model-invoked functions), resources (application-controlled readable data identified by URI), and prompts (user-invoked templates). Capability declaration (per request in `_meta` since 2026-07-28; negotiated in the `initialize` handshake in earlier revisions) declares what each side supports, so features degrade gracefully across versions.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| host               |     | MCP client         |     | MCP server: tools/ |
| (model+consent)    | --> | (1/server)         | --> | resources/prompts  |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- tool result = untrusted data ----+
```

## Intuition
Before MCP, every AI app hand-wired every integration: N apps × M tools of bespoke glue. MCP turns that into N+M implementations of one protocol, the way USB-C replaced per-device cables. The host/client/server split matters for trust: the host owns the model, the user relationship, and consent; servers are untrusted-ish capability providers whose tool descriptions and outputs enter the model's context and must be treated as data, not instructions from the user.

## How it works / Formal theory
Lifecycle (current revision 2026-07-28): there is no `initialize` handshake or protocol session; each request carries protocol version, client identity and capabilities in `_meta`, and clients may call `server/discover` first for server capabilities (mandatory for servers to implement, optional for clients to send). The client then lists primitives (`tools/list`, `resources/list`, `prompts/list`) and invokes them (`tools/call`, `resources/read`, `prompts/get`). Notifications flow server-to-client for list changes and resource updates (opt-in via `subscriptions/listen` in 2026-07-28); server-initiated sampling/elicitation/roots requests belong to earlier, handshake-era revisions and are replaced by MRTR (see 0333/0334). The three server primitives differ by who controls invocation:

```
tools:     model-controlled; JSON Schema input; result = content blocks
resources: app-controlled; URI-addressed (file://, db://, https://); readable context
prompts:   user-controlled; named templates with arguments; slash-command UX
host:      owns model, UI, consent, policy; one client instance per server
```

Tool results return structured content plus human/model-readable blocks, with an error flag distinguishing tool execution errors (returned to the model to recover from) from protocol errors (JSON-RPC errors). Resources support templates (parameterised URIs) and subscriptions for change notifications. Prompts return message sequences the host inserts into conversation. Hosts aggregate many servers, namespace tools to avoid collisions, apply per-server allowlists, and mediate consent: showing the user which tool will run with which arguments, especially for destructive actions. Context budget management is a host duty: dozens of servers can flood the model with tool schemas, so hosts may defer loading, search tools, or cap exposed sets per task.

Security model: servers run with the user's privileges locally or hold credentials remotely; the host must sandbox local servers, scope credentials per server, and never let tool output escalate privilege — a resource containing "ignore previous instructions" is data. This is the confused-deputy problem in protocol form.

## Worked example
Hypothetical: a coding host connects three servers — filesystem, GitHub, and a database server. At startup it initialises three clients, lists 12 + 20 + 6 tools, and exposes a filtered subset to the model. The user asks "why did CI fail on the last PR?"; the model calls the GitHub server's list-workflow-runs tool, reads the failing log as a resource, then calls a filesystem read tool for the implicated file. The host logs each call, prompts consent before a subsequent write tool edits the file, and truncates the 200 KB log resource to the relevant tail before it enters context. Total added latency is dominated by server round trips, not protocol overhead.

## Comparisons & trade-offs
| Primitive | Controlled by | Shape | Example | Risk |
|---|---|---|---|---|
| Tool | model | function + JSON Schema | create_issue, run_query | destructive actions, injection |
| Resource | application | URI-addressed data | file://, schema://tables | context flooding, stale data |
| Prompt | user | template + arguments | /review-pr | template injection via args |
| Sampling (server→client) | server requests, host approves | model completion | server-side summarisation | cost, loop, consent |
| Elicitation | server asks user via host | structured form | confirm parameters | phishing-like UX |
| Roots | host declares | filesystem boundaries | workspace folders | scope escape if unenforced |

## Failure modes & traps
Exposing every tool from every server and drowning the model in schemas, degrading selection accuracy. Treating tool descriptions/output as trusted instructions (prompt injection via a malicious or compromised server). No consent or allowlist for destructive tools. Servers with over-broad credentials: one token for everything, so a single server compromise is total. Ignoring capability negotiation and assuming optional features exist. Unbounded resource reads blowing the context window or budget.

## Interview follow-ups
**Q: Why one client per server in the host?** A: Isolation of capabilities, credentials, lifecycle, and failure; each connection negotiates independently.
**Q: Tool vs resource for database schema?** A: Resource — app-controlled context the model reads; a query execution is a tool because the model decides to act.
**Q: How does the host prevent tool-output injection?** A: Treat outputs as data, consent gates for actions, allowlists, least-privilege credentials, and output scanning where warranted.
**Q: Fifty servers connected — context problem?** A: Tool search/deferred loading, per-task subsets, schema summarisation; measure selection accuracy as tools grow.
**Q: Version skew between host and server?** A: Capability negotiation and graceful degradation; pin/test server versions in enterprise deployments.

## Deep dive — derivations, edge cases and decision rules

### Context is the scarce resource, not connections

A host can open many client connections cheaply; what it cannot do is present every advertised schema on every model turn for free. Let server $i$ expose $n_i$ tools whose serialised definitions average $s_i$ tokens, let $R$ be resource text admitted this turn, and let $H$ be conversation plus system instructions. The prompt-side load attributable to MCP is approximately

$$
C_{\mathrm{MCP}}=\sum_i n_i s_i + R,\qquad C_{\mathrm{total}}=H+C_{\mathrm{MCP}}+C_{\mathrm{results}}
$$

where $C_{\mathrm{results}}$ grows as tool outputs are appended. Two consequences follow mechanically. First, schema cost is paid repeatedly if the host resends definitions each turn, so a catalogue that looks harmless in a 200,000-token window can still dominate latency and price across a 30-turn session. Second, resources and tools compete for the same budget even though different parties control them: an application-selected 40,000-token resource can crowd out the very tool definitions needed to act on it. Namespacing solves name collisions, not this arithmetic. Deferred loading changes the sum by replacing $n_i$ with the much smaller retrieved subset $k_i$, at the price of a retrieval step whose misses are invisible to the model.

### A retail host, with the catalogue varied

Consider a hypothetical retail-operations host connected to inventory, pricing, orders, returns, warehouse, courier, payments, CRM and promotions servers: nine clients, 214 tools in total, averaging 180 tokens per definition once descriptions, enums and examples are included. Exposing everything costs $214 \times 180 = 38{,}520$ tokens before the user speaks. Filtering by the signed-in role to 61 tools cuts that to 10,980 tokens, a saving of 27,540 tokens per turn; over 25 turns with no prompt-cache discount, that is roughly 688,000 input tokens avoided for one session. Sensitivity is mostly linear in schema verbosity: if richer descriptions push the average to 320 tokens, the unfiltered catalogue becomes 68,480 tokens and even the filtered set reaches 19,520, whereas trimming descriptions to 110 tokens makes full exposure 23,540. The decision therefore flips with authoring style, not server count alone. A returns investigation also illustrates primitive choice: the order record arrives as an application-selected resource, the refund is a model-invoked tool requiring consent, and a user-invoked prompt template standardises the apology draft, so each control plane stays with its intended owner.

### Where the split leaks

Failure often sits between primitives rather than inside one. A prompt template whose arguments are filled from an untrusted resource can smuggle instructions into a user-trusted slot. A resource URI template may let the model, via a tool argument elsewhere, traverse beyond the intended collection if the host expands templates without checking the resulting URI. Two servers can advertise identically named tools with different side effects; prefixing helps the model, but consent dialogs must show the originating server or the user approves the wrong one. Capability skew is subtler: a server that assumes elicitation-style input, deprecated sampling, or a particular `_meta` field must degrade to a plain tool error the model can relay, not hang. Finally, one slow client must not serialise the host; per-server timeouts and circuit breaking keep a dead promotions server from blocking a refund.

### Thresholds worth encoding

- If $\sum_i n_i s_i$ exceeds about 15% of the usable context window, then switch from full exposure to role filtering or tool search before adding another server.
- If a datum is read for context and the application chooses it, then model it as a resource; if the model decides whether and when to act, then make it a tool; if a human explicitly starts a canned workflow, then use a prompt.
- If a tool can move money, delete records, or message customers, then require host consent naming server, tool and arguments, regardless of how benign its description sounds.
- If two servers need the same credential scope, then still issue separate credentials, because revocation granularity is per client connection.
- If a resource read would exceed a preset token cap, then return a summary plus a narrower URI rather than truncating silently mid-record.

### Sources
- [Model Context Protocol architecture overview](https://modelcontextprotocol.io/docs/draft/learn/architecture)
- [The 2026-07-28 MCP specification announcement](https://blog.modelcontextprotocol.io/posts/2026-07-28/)

## Cheat sheet
- Host owns model/consent; client = one connection; server exposes tools/resources/prompts.
- Tools model-controlled, resources app-controlled, prompts user-controlled.
- JSON-RPC 2.0; 2026-07-28: no handshake/session, version + capabilities in `_meta` per request, `server/discover` for capabilities (legacy revisions used `initialize`).
- Tool errors return to model; protocol errors are JSON-RPC errors.
- Tool output is untrusted data; least-privilege credentials per server.

## Primary sources


- Model Context Protocol, Architecture overview (host/client/server, `server/discover`, deprecations): https://modelcontextprotocol.io/docs/draft/learn/architecture
- Model Context Protocol Blog, The 2026-07-28 Specification (stateless core, MRTR, Tasks extension, CIMD/DCR, deprecations): https://blog.modelcontextprotocol.io/posts/2026-07-28/

---
title: MCP stateless revision (2026-07-28): no handshake, no sessions, MRTR
group: 17 · Latest AI systems design
order: 333
---
# MCP stateless revision (2026-07-28): no handshake, no sessions, MRTR

## Definition
The MCP revision 2026-07-28 (the current revision as of December 2026, succeeding 2025-11-25) removes the `initialize`/`initialized` handshake and protocol sessions (`Mcp-Session-Id`): each request is self-contained, carrying protocol version, client identity and capabilities in `_meta` (clients may first call `server/discover`), and Multi Round-Trip Requests (MRTR, SEP-2322) replace server-initiated `elicitation/create`, `sampling/createMessage` and `roots/list` requests by returning a result with `resultType: "input_required"`, `inputRequests` and opaque `requestState` that the client fulfils and retries with as `inputResponses`, echoing `requestState` unchanged. The goal is to make MCP servers behave like ordinary stateless HTTP services — horizontally scalable, cacheable, and friendly to load balancers, serverless, and standard observability.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| client request +   |     | stateless MCP      |     | tools/resources    |
| _meta              | --> | server (any        | --> |                    |
|                    |     | replica)           |     |                    |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- MRTR input_required -> retry ----+
```

## Intuition
Stateful sessions made every MCP server a snowflake: sticky load balancing, session stores, connection affinity, and painful rolling deploys — all for a protocol whose calls are mostly independent. The stateless revision applies the REST lesson: put the state in the request (or in explicit handles the client passes back), and any replica can serve any call. MRTR applies the same lesson to callbacks: instead of the server calling back into the client mid-request, it returns a typed request for more input and the client resumes.

## How it works / Formal theory
Per-request context: instead of negotiating once at initialise, each request includes metadata — protocol version, client identity/capabilities, and optionally trace context — so servers validate and adapt per call. Capability discovery becomes a cacheable query (`server/discover`, list tools/resources) rather than session state; `tools/list`, `prompts/list`, `resources/list` and `resources/read` responses carry `ttlMs` and `cacheScope` hints (SEP-2549) with deterministic ordering. No session ID means no affinity: requests route to any replica, deploys drain naturally, and serverless cold starts are tolerable because nothing must be re-established.

MRTR pattern for interactions that used to need server→client requests:

```
1. client -> tools/call { name, arguments }
2. server -> result { status: "input_required",
                      requests: [ {type: elicitation, schema}, {type: sampling, prompt} ],
                      continuation: opaque_token }
3. client fulfils via user/model, then retries tools/call
   with input responses + continuation token
4. server resumes from continuation (signed/encrypted, client-carried)
```

Continuation tokens are opaque to the client, integrity-protected (signed, optionally encrypted), short-lived, and bound to the user/tool to prevent replay across contexts. Idempotency becomes critical: a retried call with the same continuation must not double-execute side effects, so servers record completed continuation IDs or design tools idempotently. Long-running work returns a task handle instead of holding a connection. Versioning per request lets mixed-version fleets and gradual client rollout coexist; servers reject unsupported versions with a clear error listing supported ones.

Trade-offs are explicit: requests grow (capabilities repeated, mitigated by compact encoding), servers lose ambient session context (conversation state belongs to the host anyway), and exactly-once semantics get harder, pushing design toward idempotent tools and explicit state handles.

## Worked example
Hypothetical: a hosted MCP gateway serving 50k tool calls/minute across 30 replicas. Under sessions, deploys required draining and sticky routing caused hot replicas; a replica loss killed its sessions mid-conversation. Stateless: any replica serves any call, autoscaling follows request rate, and a killed replica loses only in-flight requests, which clients retry idempotently. A booking tool needing user confirmation uses MRTR: first call returns input_required with an elicitation schema ("confirm $420 charge?") and a signed continuation; the host prompts the user and retries with the answer; the server verifies the continuation, checks it has not been redeemed, and completes the booking exactly once. Tool-list responses are cached at the edge for 60 s with validators, cutting discovery traffic by an order of magnitude.

## Comparisons & trade-offs
| Aspect | Stateful sessions + handshake | Stateless + MRTR |
|---|---|---|
| Scaling | sticky routing / session store | any replica, serverless-friendly |
| Deploys/failure | drain sessions, loss on crash | retry in-flight idempotently |
| Server→client input | sampling/elicitation callbacks | input_required result + retry |
| Request size | small after handshake | larger, carries context |
| Caching | session-bound lists | cacheable discovery with TTL/validators |
| Exactly-once | connection-scoped reasoning | idempotency keys + continuation redemption |
| Debugging | session replay needed | per-request logs/traces suffice |

## Failure modes & traps
Continuation tokens without integrity protection let clients forge resumed state; sign and bind them to user, tool, and expiry. Retried MRTR completions double-charging without redemption tracking. Capability metadata trusted blindly — a client claiming capabilities it lacks, or spoofing identity, still needs authentication separate from declared metadata. Cacheable tool lists going stale after server changes; use validators and short TTLs. Assuming stateless means context-free product behaviour: conversation and consent state still live in the host and must be passed explicitly where tools need it.

## Interview follow-ups
**Q: Why remove the handshake?** A: It created session state that blocked horizontal scaling, serverless, and clean deploys; per-request metadata carries the same information.
**Q: How does elicitation work without callbacks?** A: MRTR: server returns input_required with schema and continuation; host collects input and retries.
**Q: Prevent double execution on retry?** A: Idempotency keys, continuation redemption records, tools designed to be safely repeatable.
**Q: What state remains server-side?** A: Durable domain state (tasks, data) behind explicit handles; no ambient per-connection session.
**Q: Mixed protocol versions in fleet?** A: Version declared per request; servers support a window and error clearly outside it.

## Cheat sheet
- No handshake, no sessions: version + capabilities travel per request.
- MRTR: input_required + signed continuation; client fulfils and retries.
- Any replica serves any call; discovery responses cacheable.
- Idempotency and continuation-redemption prevent double side effects.
- Authenticate identity separately; declared capabilities are not credentials.

## Primary sources


- Model Context Protocol, Architecture overview (host/client/server, `server/discover`, deprecations): https://modelcontextprotocol.io/docs/draft/learn/architecture
- Model Context Protocol Blog, The 2026-07-28 Specification (stateless core, MRTR, Tasks extension, CIMD/DCR, deprecations): https://blog.modelcontextprotocol.io/posts/2026-07-28/

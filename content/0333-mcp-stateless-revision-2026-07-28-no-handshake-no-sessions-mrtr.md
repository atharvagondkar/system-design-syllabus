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

## Deep dive — derivations, edge cases and decision rules

### What statelessness actually trades

Removing the handshake and `Mcp-Session-Id` does not delete state; it relocates state into each request and into explicit handles. Let a session-based design pay a one-off negotiation cost $A$ plus small per-call metadata $m$, amortised over $k$ calls, while the stateless design repeats fuller metadata $M$ per call and occasionally pays an MRTR round trip. The wire overhead comparison is roughly

$$
\text{session: } A + k m \qquad\text{versus}\qquad \text{stateless: } k M + r\,C_{\mathrm{MRTR}}
$$

where $r$ is the number of input-required rounds. For long sessions with tiny calls, stateless metadata is the larger term, which is the honest cost. What it buys is scheduling freedom: with no affinity, the probability that a given call lands on a sick replica is just that replica's traffic share, deploys need no session draining, and autoscaling follows request rate directly. Cacheable discovery with `ttlMs` and `cacheScope` further removes repeated list calls, often a larger saving than the metadata added. The continuation in `requestState` is client-carried state, so its integrity, expiry and binding to user and tool are part of the protocol's security, not an implementation detail.

### Insurance intake that needs documents mid-call

Take a hypothetical motor-insurance claim tool. Most submissions complete in one call, but some need a police report number or a photo upload confirmation, which the server requests through an MRTR `input_required` result carrying `inputRequests` and opaque `requestState`; the host collects the answer and retries with `inputResponses`, echoing the state unchanged. Suppose 20,000 claims arrive daily, 18% need one extra round, and 3% need two. Expected calls per claim are $1 + 0.18 + 0.03 = 1.21$ if those percentages are of all claims needing at least one and at least two rounds respectively, so the endpoint sees about 24,200 calls rather than 20,000. Sensitivity: if a stricter fraud screen raises the figures to 45% and 15%, expected calls become 1.60 per claim, or 32,000 daily, and user-facing latency grows because each round waits on a human, not a server. That sensitivity argues for asking for likely documents up front in the tool schema when the extra-round rate climbs, reserving MRTR for genuinely conditional questions.

### Edge cases created by carrying state

A client can replay an old `requestState` after the underlying claim has changed, so servers should version and expire continuations and check redemption before side effects. A client can also drop the state entirely, which must be a clean restart, never a half-applied claim. Because capabilities arrive per request in `_meta`, a buggy or malicious client can claim support it lacks; the server should treat the eventual `inputResponses` as the real test and fail legibly. Mixed-version fleets add another seam: a request declaring an unsupported protocol version deserves an error listing supported versions, not silent downgrade. Cache hints cut both ways, since a generous `ttlMs` on `tools/list` delays visibility of an emergency tool withdrawal; cache scope and TTL are safety parameters. Finally, stateless replicas make request logs self-contained, but only if trace context is propagated deliberately.

### Rules for the stateless design

- If a tool needs information only sometimes, then use MRTR input-required rounds; if it needs the same field on over roughly a third of calls, then promote that field into the initial schema.
- If a continuation can trigger payment, booking, or claim creation, then sign it, bind it to user and tool, expire it in minutes, and record redemption before executing.
- If discovery responses are cached, then keep `ttlMs` short enough that revoking a dangerous tool propagates within your incident-response budget.
- If replicas are interchangeable, then still pin durable domain state behind explicit handles such as task IDs, never in replica memory.
- If a client declares capabilities in `_meta`, then authorise from authenticated identity anyway; declarations describe features, not trust.

### Sources
- [The 2026-07-28 MCP specification announcement](https://blog.modelcontextprotocol.io/posts/2026-07-28/)
- [Model Context Protocol architecture overview](https://modelcontextprotocol.io/docs/draft/learn/architecture)

## Cheat sheet
- No handshake, no sessions: version + capabilities travel per request.
- MRTR: input_required + signed continuation; client fulfils and retries.
- Any replica serves any call; discovery responses cacheable.
- Idempotency and continuation-redemption prevent double side effects.
- Authenticate identity separately; declared capabilities are not credentials.

## Primary sources


- Model Context Protocol, Architecture overview (host/client/server, `server/discover`, deprecations): https://modelcontextprotocol.io/docs/draft/learn/architecture
- Model Context Protocol Blog, The 2026-07-28 Specification (stateless core, MRTR, Tasks extension, CIMD/DCR, deprecations): https://blog.modelcontextprotocol.io/posts/2026-07-28/

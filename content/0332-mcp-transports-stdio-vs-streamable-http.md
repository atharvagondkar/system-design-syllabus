---
title: MCP transports: stdio vs Streamable HTTP
group: 17 · Latest AI systems design
order: 332
---
# MCP transports: stdio vs Streamable HTTP

## Definition
MCP defines two standard transports: stdio, where the host launches the server as a local subprocess and exchanges newline-delimited JSON-RPC over its stdin/stdout, and Streamable HTTP, where a remote server exposes a single HTTP endpoint accepting POSTed JSON-RPC messages and optionally streaming responses via Server-Sent Events. Transport choice determines deployment topology, authentication, scalability, and trust boundary: stdio implies local code execution with user privileges; HTTP implies a network service needing auth, TLS, and multi-tenancy design.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| host subprocess    |     | JSON-RPC messages  |     | remote server      |
| (stdio)            | --> |                    | --> | (Streamable HTTP)  |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- SSE / subscriptions ----+
```

## Intuition
Stdio is a plug-in on your desk: zero network, zero auth ceremony, but the server code runs as you, so installing it is an act of trust like running any binary. Streamable HTTP is a web API: centrally operated, updatable, and scalable, but now identity, authorisation, rate limits, and session management are your problems. The protocol messages are the same; everything around them changes.

## How it works / Formal theory
Stdio: host spawns the process, writes JSON-RPC messages to stdin, reads from stdout; stderr is for logging and must not carry protocol traffic. Lifecycle is process lifecycle: host terminates the child on shutdown. No ports, no auth — the trust decision was launching it. Configuration (command, args, env vars for API keys) lives in host settings; secrets in env are visible to the process and potentially to other local processes, a known weakness.

Streamable HTTP: client POSTs each JSON-RPC message to one endpoint (e.g. /mcp). Server responds either with a single JSON body or an SSE stream for incremental messages (progress, notifications, server-initiated requests). Sessions belong to handshake-era revisions (up to 2025-11-25), identified by a server-issued `Mcp-Session-Id` header, with an optional GET SSE stream for server-initiated messages. Revision 2026-07-28 removes the handshake, the session header and that GET stream: requests are self-contained, Streamable HTTP requests must carry `Mcp-Method` and `Mcp-Name` headers, and change notifications use an opt-in `subscriptions/listen` stream. Requirements: TLS, Origin header validation to prevent DNS-rebinding attacks against localhost servers, authentication (OAuth 2.1 for user-delegated access), and resumability ideas via event IDs on streams.

```
stdio:           host --spawn--> server process; stdin/stdout JSON-RPC lines
streamable HTTP: POST /mcp  (JSON-RPC) -> JSON response OR text/event-stream
                 optional GET /mcp -> SSE for server-initiated messages
                 2026-07-28: Mcp-Method/Mcp-Name headers, no session; Origin + TLS + OAuth
```

Scaling HTTP servers: stateless request handling scales horizontally; stateful sessions need sticky routing or shared session stores, which is why later revisions move stateless. Timeouts, heartbeats on SSE, proxy buffering (disable for streams), and load-balancer idle timeouts are the operational details that break naive deployments. Message size limits and backpressure matter when tools return large resources.

## Worked example
Hypothetical: a team ships an internal docs MCP server. Local stdio version wraps a CLI with the developer's own credentials — fine for individuals, but every laptop runs code with broad repo access and versions drift. They move to Streamable HTTP behind the corporate gateway: OAuth tokens identify the user, the server enforces per-user document permissions, one deployment updates for everyone, and audit logs centralise. Load: 2,000 developers, peak 300 tool calls/s; stateless handlers behind a load balancer with SSE for long-running search progress; p95 tool latency dominated by the search backend (200 ms), transport adds ~5 ms. Origin validation and TLS are enabled after a security review flags DNS rebinding against developer machines running local variants.

Operationally, transport choice also determines debugging: stdio servers can be exercised from a terminal with scripted JSON-RPC messages, while HTTP servers need request logging, trace propagation, and health endpoints that distinguish process liveness from upstream dependency readiness for load balancer decisions.

## Comparisons & trade-offs
| Aspect | stdio | Streamable HTTP |
|---|---|---|
| Deployment | local subprocess per host | central service, many clients |
| Trust | code runs as user; install = trust | network service; authn/authz required |
| Auth | env vars / inherited credentials | OAuth 2.1, scoped tokens |
| Scaling | one user, one machine | horizontal, multi-tenant |
| Updates | per-user package updates | server-side, instant |
| Latency | minimal | network RTT + TLS |
| Failure modes | process crash, version drift | proxies, SSE buffering, session affinity |
| Audit | local only | central logging |

## Failure modes & traps
Logging to stdout in a stdio server corrupts the JSON-RPC stream — logs go to stderr. Local HTTP servers without Origin validation are vulnerable to DNS-rebinding from malicious websites. SSE through buffering proxies delivers nothing until the buffer flushes; disable proxy buffering and send heartbeats. Stateful sessions pinned to one node break rolling deploys. Secrets in stdio env config committed to dotfiles/repos. Assuming HTTP transport alone provides authorisation — authentication identifies the caller; per-tool/per-resource authorisation is still server logic.

## Interview follow-ups
**Q: When is stdio the right choice?** A: Local tools needing filesystem/OS access, single-user, offline; accept code-execution trust and per-user updates.
**Q: Remote server for a whole company?** A: Streamable HTTP, OAuth, per-user authorisation, central audit, stateless scaling.
**Q: Why single endpoint with optional SSE?** A: Simpler than separate REST+websocket surfaces; POST for requests, streaming only when server needs to push.
**Q: Session affinity problems?** A: Sticky routing or shared session state; stateless revisions remove the issue by carrying context per request.
**Q: Protect a localhost HTTP server?** A: Bind loopback, validate Origin, require auth token; treat browsers as attackers.

## Cheat sheet
- stdio: subprocess, stdin/stdout JSON-RPC, stderr for logs, trust = code execution.
- Streamable HTTP: POST /mcp -> JSON or SSE; 2026-07-28 adds Mcp-Method/Mcp-Name headers, removes sessions/GET stream, notifications via subscriptions/listen (legacy: optional GET stream).
- Origin validation + TLS + OAuth for HTTP; DNS rebinding is the local-server threat.
- Disable proxy buffering for SSE; heartbeats vs idle timeouts.
- Stateless handlers scale; stateful sessions need affinity or shared store.

## Primary sources


- Model Context Protocol, Architecture overview (host/client/server, `server/discover`, deprecations): https://modelcontextprotocol.io/docs/draft/learn/architecture
- Model Context Protocol Blog, The 2026-07-28 Specification (stateless core, MRTR, Tasks extension, CIMD/DCR, deprecations): https://blog.modelcontextprotocol.io/posts/2026-07-28/
- Model Context Protocol, Transports (handshake-era stdio/Streamable HTTP baseline; superseded in part by 2026-07-28): https://modelcontextprotocol.io/specification/2025-06-18/basic/transports

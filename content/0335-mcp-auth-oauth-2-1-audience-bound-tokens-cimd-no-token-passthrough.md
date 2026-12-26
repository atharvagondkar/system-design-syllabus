---
title: MCP auth: OAuth 2.1, audience-bound tokens, CIMD, no token passthrough
group: 17 · Latest AI systems design
order: 335
---
# MCP auth: OAuth 2.1, audience-bound tokens, CIMD, no token passthrough

## Definition
MCP authorisation for remote servers is built on OAuth 2.1: the MCP server acts as an OAuth resource server, the client obtains access tokens from an authorisation server, and tokens are audience-bound to the specific MCP server they were issued for. Client ID Metadata Documents (CIMD) let clients identify themselves via a hosted metadata document URL instead of pre-registration, and token passthrough — forwarding a token the client received for another service onward to downstream APIs — is prohibited. Together these rules prevent confused-deputy attacks across the agent tool chain.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| MCP client + PKCE  |     | authorization      |     | MCP server (aud-   |
|                    | --> | server (CIMD)      | --> | bound token)       |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- token exchange downstream ----+
```

## Intuition
An agent with twenty tool servers is a deputy holding twenty keys. If tokens are not bound to their intended server, a malicious or compromised server can replay a token meant for it against your email or payment API. Audience binding makes each key fit one lock. CIMD solves the registration bottleneck: thousands of MCP clients cannot pre-register with every authorisation server, so identity becomes a verifiable document the client hosts, like a business card with cryptographic accountability.

## How it works / Formal theory
Flow: client discovers the server's authorisation requirements (protected resource metadata pointing to authorisation server(s)); client runs OAuth 2.1 authorisation code flow with PKCE (no implicit flow, no password grant); authorisation server issues an access token with audience (aud) set to the MCP server's canonical URI and scopes limiting tools/actions; client presents the token as Bearer over TLS; server validates signature, issuer, audience, expiry, and scope on every request. Resource indicators (RFC 8707) let the client request tokens for a specific resource, enabling audience binding.

CIMD: the client's client_id is an HTTPS URL hosting a JSON metadata document (name, redirect URIs, grant types, keys). The authorisation server fetches and validates it, checks redirect URIs against the document, and can apply policy by domain. Dynamic Client Registration (DCR) is formally deprecated in MCP 2026-07-28 in favour of CIMD (it still works for backward compatibility); CIMD replaces DCR's anonymous, unaccountable registrations while avoiding manual pre-registration for every client-server pair. Clients must also validate the RFC 9207 `iss` authorization-response parameter before redeeming a code, and client credentials are bound to the issuer that minted them.

No token passthrough: if the MCP server needs to call a downstream API, it must obtain its own token (e.g. via token exchange, RFC 8693, or its own client credentials / on-behalf-of flow with proper audience), never forward the inbound MCP token. Passthrough breaks audience validation downstream, leaks tokens to services they were not meant for, and destroys audit attribution.

```
token: iss=auth server, aud=https://mcp.example.com, scope=tools:read docs:search
server validates: signature, iss, aud == self, exp, scope per tool
downstream call: token exchange -> new token aud=downstream API (never passthrough)
CIMD: client_id = https://client.example/metadata.json (fetched + validated)
```

Scopes should be least-privilege and tool-aware: read vs write, per-resource-class, with step-up authorisation for sensitive tools. Short token lifetimes with refresh rotation limit replay windows.

## Worked example
Hypothetical: a company MCP server for CRM access. An employee's AI host discovers auth metadata, runs authorisation code + PKCE with CIMD client identity, and receives a token audience-bound to the CRM MCP server with scopes crm:read. The model can search accounts; a write tool (update opportunity) requires crm:write, triggering step-up consent. The MCP server calls the internal CRM API using token exchange: it presents the inbound token to the auth server and receives a downstream token audience-bound to the CRM API with the user's identity preserved for audit. A compromised third-party MCP server elsewhere cannot replay the CRM token — wrong audience — and the CRM server never forwards raw inbound tokens onward. Audit logs show user, client, tool, and scope for every call.

## Comparisons & trade-offs
| Mechanism | Solves | Cost / caveat |
|---|---|---|
| OAuth 2.1 + PKCE | delegated user auth, no passwords | flow complexity in clients |
| Audience-bound tokens | replay across servers | auth server must support resource indicators |
| CIMD | client identity without pre-registration | metadata hosting, fetch validation, caching |
| Dynamic client registration | zero-setup clients | anonymous, abuse-prone, deprecated direction |
| Token exchange downstream | attribution + correct audience | extra auth-server integration |
| Token passthrough | (convenience only) | prohibited: confused deputy, audit loss |
| API keys | simple service auth | no user delegation, rotation burden |

## Failure modes & traps
Accepting tokens without audience validation — any token from the same issuer works everywhere. Passthrough to downstream APIs because it is easy. Over-broad scopes ("full access") negating least privilege. CIMD metadata fetched without validating redirect URIs or caching safely (SSRF via metadata URL). Long-lived tokens with no revocation path. Confusing authentication with authorisation: a valid token does not mean this user may call this tool on this record — per-tool and per-record checks remain server logic.

## Interview follow-ups
**Q: Why audience-bind tokens?** A: Prevents a token issued for one MCP server being replayed against another service — the confused-deputy defence.
**Q: Server needs downstream API access?** A: Token exchange or its own credentials with user context; never forward the inbound token.
**Q: CIMD vs dynamic registration?** A: CIMD gives accountable, host-verifiable client identity without pre-registration; anonymous registration is abuse-prone.
**Q: Scope design for tools?** A: Read/write split, per-domain scopes, step-up for destructive tools, short lifetimes.
**Q: Token stolen — blast radius?** A: One audience, limited scopes, short expiry; revocation and anomaly detection bound the rest.

## Cheat sheet
- OAuth 2.1 auth code + PKCE; MCP server is a resource server.
- Validate iss, aud (== self), exp, scope on every request.
- CIMD: client_id is a hosted metadata URL; validate redirects from it.
- No token passthrough; token exchange for downstream calls.
- Least-privilege scopes, step-up for writes, short token lifetimes.

## Primary sources


- Model Context Protocol, Architecture overview (host/client/server, `server/discover`, deprecations): https://modelcontextprotocol.io/docs/draft/learn/architecture
- Model Context Protocol Blog, The 2026-07-28 Specification (stateless core, MRTR, Tasks extension, CIMD/DCR, deprecations): https://blog.modelcontextprotocol.io/posts/2026-07-28/
- Model Context Protocol, Authorization specification (OAuth 2.1, CIMD, audience binding, no token passthrough; pre-2026-07-28 text, read with the 2026-07-28 release notes above): https://modelcontextprotocol.io/specification/2025-11-25/basic/authorization

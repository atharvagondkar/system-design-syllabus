---
title: MCP gateway, registry and tool discovery at scale
group: 17 · Latest AI systems design
order: 336
---
# MCP gateway, registry and tool discovery at scale

## Definition
An MCP gateway is an intermediary that aggregates many MCP servers behind one endpoint for hosts: routing tool calls, enforcing authentication/authorisation policy, applying rate limits and budgets, logging/auditing, and presenting a curated, namespaced tool catalogue. A registry is the catalogue service where servers are published, discovered, versioned, and vetted. Together they are the enterprise control plane for agent tools — the equivalent of an API gateway plus service registry, adapted to model-facing semantics like tool-schema size and consent.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| hosts              |     | MCP gateway        |     | upstream MCP       |
|                    | --> | (policy/audit)     | --> | servers            |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- registry: vet/version/revoke ----+
```

## Intuition
Connecting a host directly to fifty servers means fifty credential sets, fifty trust decisions, and a model drowning in hundreds of tool schemas. The gateway collapses that to one governed connection: identity is checked once, policy (which teams may use which tools, with what limits) is enforced centrally, and the catalogue exposed to the model is filtered per user and task. The registry answers the prior question: which servers exist, who owns them, and are they safe to connect at all?

## How it works / Formal theory
Registry functions: publish server metadata (name, version, tools/resources/prompts, transport, auth requirements, owner, data classification), signing/provenance, vetting workflow (security review, tool-description scanning for injection), versioning with compatibility notes, and discovery APIs. Hosts/gateways query the registry rather than hard-coding server lists.

Gateway data plane: terminate host connection (Streamable HTTP), authenticate user/client, aggregate tool lists from upstream servers with namespacing (server.tool) to prevent collisions, filter by policy, and route calls. Cross-cutting enforcement: per-user/per-tool authorisation, rate limits and token/cost budgets, argument validation against schemas, PII/secret scanning on inputs and outputs, timeouts, retries only for idempotent tools, circuit breakers per upstream, and full audit logs (who, which tool, arguments hash, result status, latency, cost).

```
host -> gateway -> [policy: authz, limits, scanning] -> server A/B/C
registry: publish/discover/version/vet servers; gateway syncs catalogue
catalogue exposed = f(user, task, policy)  (subset, namespaced)
tool search: semantic retrieval over tool descriptions for large catalogues
```

Catalogue size management is MCP-specific: hundreds of schemas degrade model tool selection and burn context. Gateways support tool search (retrieve relevant tools per task), deferred loading, and per-task allowlists. Caching tool lists with validators, health-checking upstreams, and degrading gracefully (hide tools from down servers) keep hosts stable. Multi-tenancy: tenant-scoped credentials to upstreams, isolation of data and logs, per-tenant quotas.

## Worked example
Hypothetical: an enterprise with 60 internal MCP servers and 5,000 employees using AI hosts. Without a gateway, each host config lists servers manually and credentials proliferate. With registry + gateway: teams publish servers through review (owner, data classification, tool scan); employees connect their host to one gateway endpoint with SSO; the gateway exposes tools filtered by the employee's groups — finance sees ERP tools, support sees CRM tools — typically 30-60 tools instead of 800. Policy blocks a write tool in production data without step-up approval; budgets cap a runaway agent at 500 tool calls/hour; audit logs feed compliance review. When a server ships a breaking tool-schema change, the registry pins the previous version for hosts until they upgrade. Mean time to revoke a compromised server: one gateway policy change, effective everywhere in seconds.

Observability deserves explicit design: per-tool latency/error/cost dashboards, traces that stitch host request to gateway routing to upstream execution, and alerts on policy denials or scanning hits that may indicate injection attempts. Cost governance follows from the same telemetry — chargeback per team for tool and model spend, budget alerts before hard caps, and identification of tools whose usage does not justify their risk or maintenance. The gateway also becomes the natural place for shadow evaluation of new server versions: mirror a sample of calls, compare results, and promote through the registry only when behaviour matches expectations.

## Comparisons & trade-offs
| Approach | Wins when | Loses when |
|---|---|---|
| Direct host→servers | few servers, individual use | credential sprawl, no central policy |
| Gateway aggregation | enterprise scale, governance | extra hop, gateway as critical infra |
| Registry only (no gateway) | discovery/vetting, direct data path | enforcement per host, inconsistent |
| Gateway + registry | full control plane | build/operate cost |
| Tool search/deferred loading | huge catalogues | retrieval misses hide needed tools |
| Static allowlists | predictability, safety | catalogue agility |

## Failure modes & traps
Gateway as single point of failure or latency bottleneck — scale it statelessly, cache catalogues, circuit-break upstreams. Tool-name collisions across servers silently shadowing each other without namespacing. Registry entries without vetting: a malicious server with injected tool descriptions reaches every host. Policy enforced at gateway but bypassable by direct server connections — network controls must force the path. Audit logs capturing secrets/PII from tool arguments. Exposing the full catalogue to the model because filtering was skipped, degrading selection quality.

## Interview follow-ups
**Q: Why not let hosts connect directly?** A: At enterprise scale: credentials, policy, audit, revocation, and catalogue size all need a control point.
**Q: Model overwhelmed by 800 tools?** A: Per-user/task filtering, tool search with deferred loading, namespacing; measure selection accuracy.
**Q: Compromised server response?** A: Revoke in registry/gateway, rotate its credentials, audit its past calls, notify owners — one action propagates.
**Q: Gateway latency budget?** A: Stateless routing, cached policy/catalogue, scanning sized to risk; single-digit ms added typically.
**Q: Versioning tool schemas?** A: Registry pins versions, compatibility checks in CI, gradual rollout per host cohort.

## Cheat sheet
- Registry: publish, vet, version, discover servers with owners and data class.
- Gateway: one endpoint, authz, limits/budgets, scanning, audit, routing.
- Namespace tools (server.tool); filter catalogue per user/task; tool search at scale.
- Force traffic through gateway; direct connections bypass policy.
- Revocation in one place must propagate in seconds.

## Primary sources


- Model Context Protocol, Architecture overview (host/client/server, `server/discover`, deprecations): https://modelcontextprotocol.io/docs/draft/learn/architecture
- Model Context Protocol Blog, The 2026-07-28 Specification (stateless core, MRTR, Tasks extension, CIMD/DCR, deprecations): https://blog.modelcontextprotocol.io/posts/2026-07-28/
- Model Context Protocol, Authorization specification (OAuth 2.1, CIMD, audience binding, no token passthrough; pre-2026-07-28 text, read with the 2026-07-28 release notes above): https://modelcontextprotocol.io/specification/2025-11-25/basic/authorization

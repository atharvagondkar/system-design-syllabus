---
title: Case: design an enterprise MCP gateway
group: 17 · Latest AI systems design
order: 418
---
# Case: design an enterprise MCP gateway

## Prompt, objective and constraints
Design an enterprise gateway through which all AI agents and assistants access MCP (Model Context Protocol) tool servers — internal systems (CRM, ticketing, code, data warehouse) and approved third-party servers — with centralised security, policy, observability and cost control. Objective: enable broad tool access for agents without each team wiring credentials and security independently, and without shadow MCP servers bypassing controls. Constraints: regulated data, multiple identity providers/tenants, existing MCP clients (IDEs, chat assistants, agent frameworks), latency-sensitive interactive use, audit requirements.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| enterprise hosts   |     | MCP gateway +      |     | internal MCP       |
|                    | --> | registry           | --> | servers            |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- revoke in seconds ----+
```

## Clarifying questions
- Scale: users/agents, tool calls/day, servers count? Assume 20k employees, 150 approved servers, 3M tool calls/day, peak 300 calls/sec.
- Deployment: cloud, on-prem, hybrid? Assume hybrid — some servers must run near internal systems; gateway federates.
- Risk tiers: read-only vs state-changing vs irreversible tools; data classifications per server.
- Client types and auth: interactive user-delegated vs autonomous agent workloads.

## Structure of the answer
Server registry and approval → identity and token brokering → policy enforcement (allowlists, scopes, confirmation) → protocol handling (MCP transports, tool definition pinning) → observability/audit → operations (rollout, incident response, shadow-server discovery).

## Quantified model solution
**Registry and approval.** Central catalogue of MCP servers: owner, version, tool definitions (name/description/schema) hashed and pinned at approval, data classification, permission scopes, egress destinations. Definition changes block pending re-approval with diff review — the rug-pull defence. Per-team/role allowlists determine which servers/tools each client population sees; tool lists are filtered per caller, reducing both risk and context bloat (150 servers × 20 tools = 3,000 tool definitions is unusable context; filtered views show tens).

**Identity and token brokering.** Users authenticate via enterprise IdP (OIDC/SAML); agents present workload identity plus user-delegated grant where applicable. The gateway brokers downstream credentials: OAuth token exchange/on-behalf-of for SaaS APIs, vaulted secrets for internal systems, short-lived audience-bound tokens per call. Clients and agents never see raw downstream credentials. Effective permission = user grant ∩ agent policy ∩ tool scope ∩ resource policy.

**Policy enforcement.** Per-tool scopes (read/write/delete, resource constraints, value caps), argument validation against schemas plus semantic rules (recipient domains, amount limits), DLP scanning of arguments/results for secrets/PII, egress allowlists, rate limits per user/team/tool in calls and data volume, confirmation gates for irreversible actions with parameter display, idempotency keys for state-changing calls.

**Protocol and performance.** Gateway speaks MCP to clients (streamable HTTP/SSE; stdio servers wrapped/hosted in managed runtime with sandboxing — restricted filesystem/network, resource limits). Hypothetical budget: gateway adds p95 ≤ 25ms per call (auth cached, policy compiled, DLP streaming where possible) against tool latencies 50ms–3s; 300 calls/sec peak is modest for stateless replicas; connection management for long-lived SSE sessions is the scaling concern, handled with sticky-free session state in Redis-class store and regional deployment near users/servers.

**Observability and audit.** Every call logged: caller chain (user/agent/grant), server/tool definition version, argument hash plus vaulted payload for reconstruction, policy decisions, latency, outcome. Dashboards per server/tool/team: volume, error rate, denial rate, data volume egress. Anomaly alerts: novel destinations, volume spikes, denial storms (possible injection probing). Audit retention per regulatory need, tamper-evident storage.

**Shadow MCP control.** Endpoint/network discovery for unapproved servers, IDE/client configuration management pushing gateway endpoints, egress rules so direct server connections fail, and a fast approval path so teams are not incentivised to bypass.

**Deployment mapping.** AWS: EKS/ECS gateway, ALB, IAM + Secrets Manager/KMS, DynamoDB/Postgres registry, ElastiCache sessions, WAF. GCP: GKE/Cloud Run, Cloud Load Balancing, IAM/Secret Manager, Cloud SQL, Memorystore. Azure: AKS/Container Apps, API Management or App Gateway, Entra ID, Key Vault, Azure SQL/Cosmos, Azure Managed Redis. On-prem/hybrid: same gateway container near internal systems, federated registry/policy sync.

## Alternatives and when each wins
**Direct client-to-server connections with endpoint management** wins for tiny, trusted, read-only deployments — zero gateway latency/complexity, but no central policy, audit or credential brokering. **Per-team gateways** win when domains have genuinely different compliance regimes and central team is a bottleneck, at the cost of inconsistent policy. **Central enterprise gateway** wins at scale with mixed risk tiers, regulated data and audit needs — the stated constraints.

## Scaling
Stateless gateway replicas behind load balancers; policy and registry cached with push invalidation (revocation must propagate in seconds); session state externalised; regional cells for latency and data residency; per-server circuit breakers and bulkheads so one failing MCP server cannot cascade; load shedding by priority (interactive over batch agents). Watch DLP scanning cost at high payload volumes — tier inspection by data classification.

## Traps
- Approving servers once with silent auto-updates; rug pulls inherit trust.
- Tool descriptions treated as trusted instructions in client context.
- Gateway brokering credentials but not scoping them per tool/resource.
- Showing all tools to all callers: context bloat plus unnecessary attack surface.
- Audit logs without definition versions, making past-call reconstruction impossible.
- Approval process so slow that shadow servers proliferate.

## Interview follow-ups
**Q: Tool poisoning incident response?** A: Pinning blocks changed definitions; revoke server version at gateway, audit historical calls under prior definitions, rotate brokered credentials, notify owners/users.
**Q: Shadow MCP servers?** A: Discovery, network egress control, managed client config, and a fast approval lane; measure bypass attempts.
**Q: Latency budget of the gateway hop?** A: p95 ≤ ~25ms added via auth/policy caching and compiled policies; DLP tiered by classification; regional deployment.
**Q: Local stdio servers?** A: Host in managed sandboxed runtime or wrap with endpoint agent enforcing same policy/audit; never unsandboxed with user credentials.
**Q: Per-team allowlists vs global?** A: Global registry, team/role-scoped views and scopes; least privilege by default, expansion by approval.

## Rubric
Strong answers: registry with pinned definitions and re-approval, identity + token brokering with scoped grants, per-caller tool filtering, argument/DLP/egress policy, confirmation gates, complete audit with versions, shadow-server control, quantified latency/scale. Weak answers: a reverse proxy with API keys and logging, ignoring definition integrity and credential scoping.

## 60–90 second closing
"The gateway is the control plane for tool access: servers are registered, vetted and pinned by definition hash, so rug pulls block pending re-approval. Callers authenticate as users or agents with delegated grants; the gateway brokers short-lived, scoped downstream credentials so clients never hold raw secrets. Policy — allowlists, per-tool scopes, argument validation, DLP, egress rules, confirmation for irreversible actions — is enforced per call, and every call is audit-logged with definition versions. Filtered tool views keep context usable and attack surface small. With p95 overhead around 25ms and regional stateless replicas, it scales to enterprise volume while making shadow servers both detectable and unnecessary."

## Primary sources


- Model Context Protocol, Architecture overview (host/client/server, `server/discover`, deprecations): https://modelcontextprotocol.io/docs/draft/learn/architecture
- Model Context Protocol Blog, The 2026-07-28 Specification (stateless core, MRTR, Tasks extension, CIMD/DCR, deprecations): https://blog.modelcontextprotocol.io/posts/2026-07-28/
- Agent2Agent Protocol Specification (latest released 1.0.0; Agent Card, operations, bindings, task states): https://a2a-protocol.org/dev/specification/
- Agent2Agent Protocol Specification 0.3.0 (legacy method/state names, for migration contrast): https://a2a-protocol.org/v0.3.0/specification/
- AWS Documentation, Amazon Bedrock AgentCore overview (Harness, Runtime, Gateway, MCP/A2A): https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/what-is-bedrock-agentcore.html
- Google Cloud Documentation, Gemini Enterprise Agent Platform name changes (Vertex AI -> Agent Platform, Agent Engine -> Agent Runtime, Vertex AI Search -> Agent Search, Vector Search 2.0 -> Agent Retrieval): https://cloud.google.com/gemini-enterprise-agent-platform/vertex-ai-name-changes
- Microsoft Learn, Microsoft Foundry capability reference (models, agents, observability, guardrails): https://learn.microsoft.com/en-us/azure/foundry/concepts/capability-reference

## Deep dive — derivations, edge cases and decision rules

### Context budget and policy-check cost
Tool definitions consume model context before any work begins. If each visible tool costs $180$ tokens of name, description, and schema, showing $120$ tools costs $21{,}600$ tokens per request. At $2$ million requests/day, that is $43.2$ billion definition tokens daily, mostly repeated. Filtering to $12$ relevant tools cuts this to $2{,}160$ tokens per request and $4.32$ billion daily, while also reducing selection confusion. Gateway design is therefore partly a context-economics problem: registry size must not translate into prompt size.

$$
\text{definition tokens}=T_{visible}\times \bar{s},\qquad
\text{daily cost}\propto \text{requests}\times T_{visible}\times \bar{s}
$$

Policy cost scales differently. Auth, scope checks, schema validation, and DLP scanning add latency per call; DLP over a $200$ KB result dominates a $2$ KB argument check. Tiering inspection by payload size and data classification keeps p95 overhead bounded. Caching policy decisions is safe only when cache keys include caller, grant, tool version, and relevant argument classes.

### A second example: hospital network gateway
Hypothetical: $9{,}000$ clinicians and agents use $85$ MCP servers for scheduling, records, billing, and research. Peak load is $140$ calls/s; mean tool latency is $420$ ms. Gateway checks add $18$ ms p95 when DLP scans arguments only, but scanning full record results raises p95 added latency to $95$ ms and CPU cost $6\times$. Sensitivity: if research agents begin exporting $5$ MB cohort files through tool results, DLP scanning becomes the bottleneck and queues form behind bulk transfers; streaming inspection, size caps, and a separate bulk-export path with approval restore interactive latency. If visible tools per clinician fall from $90$ to $15$ through role filtering, definition tokens per session drop from about $16{,}200$ to $2{,}700$, freeing context for patient history and reducing wrong-tool selection. If approval for new servers takes three weeks, shadow servers appear; a five-day standard lane plus $24$-hour read-only provisional lane changes incentives more than enforcement memos.

Revocation propagation is a capacity number: policy caches with $5$-minute TTL leave up to $300$ seconds of unauthorised calls; at $140$ calls/s that is $42{,}000$ potential calls, so high-risk revocations need push invalidation.

### Failure corners
Stdio servers on laptops bypass network controls unless endpoint agents enforce gateway routing. Token brokering can mint overly broad downstream tokens if scopes are mapped lazily. Circuit breakers that fail open during gateway overload remove policy exactly under stress. Audit payloads containing clinical data become a high-value target. Tool-result DLP may redact legitimate identifiers needed for care, pushing users to unsafe workarounds.

### Decision rules
If visible tool definitions exceed $4{,}000$ tokens for a role, then filter by task and role before adding model context. If DLP adds more than $50$ ms p95 on interactive calls, then tier inspection and move bulk payloads to approved export paths. If revocation propagation exceeds $60$ seconds, then use push invalidation for state-changing tools. If server approval exceeds five business days, then create a provisional read-only lane with enhanced monitoring. If a server cannot pin definitions and emit versioned audit events, then exclude it from regulated data tiers.

Gateway operations need a fast lane and a firm lane. Low-risk read-only servers with pinned definitions can receive provisional approval quickly, while state-changing or regulated servers require deeper review, load testing, and incident contacts. Publish approval status, definition diffs, and deprecation notices where developers actually work, not only in a central wiki. Measure shadow-server discovery, bypass attempts, denial rates, and time-to-approval as gateway health metrics. Client configuration management should make the gateway the easiest path: preconfigured endpoints, single sign-on, and helpful errors when tools are blocked. Security that depends on developers choosing friction will lose.

Quarterly reviews should revalidate server owners, scopes, egress destinations, and definition pins, removing dormant approvals before they become forgotten attack surface inside otherwise well-governed enterprise estates.

### Sources
- [Model Context Protocol architecture](https://modelcontextprotocol.io/docs/draft/learn/architecture)
- [RFC 8693: OAuth 2.0 Token Exchange](https://www.rfc-editor.org/rfc/rfc8693)

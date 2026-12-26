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

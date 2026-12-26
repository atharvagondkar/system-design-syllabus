---
title: Case: design a multi-agent platform (A2A + MCP + gateway)
group: 17 · Latest AI systems design
order: 417
---
# Case: design a multi-agent platform (A2A + MCP + gateway)

## Prompt, objective and constraints
Design a platform where multiple specialised agents — internal teams' agents and selected external partner agents — discover each other, delegate tasks, and use tools, safely and observably. Objective: let product teams ship agents that compose (research → analysis → action) without each team rebuilding identity, tool access, budgets, tracing and evals. Constraints: multi-tenant, regulated data in some domains, agents from different vendors/frameworks, cost must be attributable per team/task, and a misbehaving agent must be containable in minutes.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| clients            |     | agent gateway      |     | specialist agents  |
|                    | --> | (A2A+MCP)          | --> | + tools            |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- policy/budget/audit ----+
```

## Clarifying questions
- Scale: how many agents, tasks/day, concurrency, task duration (seconds vs hours)? Assume 200 registered agents, 500k tasks/day, p95 task 3 minutes, some long-running async tasks.
- Trust boundaries: internal only or external agents too? Assume internal plus vetted partners, cross-org delegation with scoped authority.
- Action risk: read-only advice or state-changing tools (payments, emails, record updates)? Assume both, tiered by impact.
- Latency/cost SLOs and data-residency requirements per domain.

## Structure of the answer
Registry and identity → delegation protocol (A2A) → tool gateway (MCP) → policy/budget enforcement → tracing/evals → operations (rollout, kill switches, incident response). State the core principle early: the platform owns trust, routing and accounting; agents own task logic.

## Quantified model solution
**Registry and identity.** Every agent registers with a signed agent card: identity, owner, capabilities/skills, input/output schemas, data classifications handled, SLOs, version. Workload identity (mTLS) per agent service; registry entries versioned, changes to capabilities or permissions require owner approval. Discovery via capability search with policy filtering — an agent only sees agents/tools its tenant and data classification allow.

**Delegation (A2A).** Task lifecycle: submitted → working → input-required → completed/failed/canceled, with async notifications (webhooks/polling) for long tasks and streaming for interactive ones. Delegation carries an attenuated authority grant: scopes, spend cap, expiry, data-classification ceiling. Sub-delegation only narrows. Depth and fan-out limits (e.g. depth ≤ 4, fan-out ≤ 16) plus per-task budgets prevent runaway recursion.

**Tool gateway (MCP).** All tool access flows through a gateway fronting MCP servers: approved server registry with pinned tool definitions, per-tool permission scopes, argument validation, egress allowlists, rate limits, idempotency keys for state-changing tools, and confirmation gates for irreversible actions. Agents never hold raw downstream credentials; the gateway brokers tokens per call based on the task grant.

**Budgets and accounting.** Per-task token/dollar/tool-call budgets enforced in the platform runtime, not prompts. Hypothetical maths: 500k tasks/day, avg 6 model calls + 9 tool calls per task, avg model cost $0.012/call → ~$36k/day model spend; platform must attribute this per team/task/agent version and hard-stop tasks at budget (default cap e.g. $2/task, team-configurable). Gateway overhead budget: p95 added latency ≤ 30ms per tool call against tool latencies of 100ms–2s.

**Tracing and evals.** One trace tree per task across agents/models/tools/retrievers with version attribution; sampled judge grading plus outcome signals; failure mining into regression suites per agent; platform-level SLOs on task success, cost/task, delegation failure rate.

**Safety and containment.** Kill switches per agent, per tool, per tenant; quarantine mode (read-only) for suspect agents; anomaly detection on spend, tool patterns, egress; audit trail of delegations, approvals and state-changing calls with grant chain.

**Deployment mapping.** AWS: EKS/ECS for agents and gateway, API Gateway/ALB ingress, IAM roles per agent, Secrets Manager/KMS, DynamoDB/Postgres registry, SQS/EventBridge for async tasks, OpenTelemetry to CloudWatch/X-Ray or external backend. GCP: GKE/Cloud Run, Apigee/API Gateway, IAM service accounts, Pub/Sub, Cloud SQL/Spanner, Secret Manager. Azure: AKS/Container Apps, API Management, Entra ID managed identities, Service Bus, Cosmos DB/Azure SQL, Key Vault. The design is cloud-portable; identity and queue primitives differ.

## Alternatives and when each wins
**Monolith agent with many tools** wins when one team, one domain, low composition need — far simpler; platform overhead unjustified below ~5 agents or single trust boundary. **Decentralised peer-to-peer agents without gateway** wins for open ecosystems with no central operator, but sacrifices uniform policy, accounting and containment; acceptable only for read-only/low-risk tasks. The platform design wins when many teams, mixed trust, state-changing tools and cost accountability coexist.

## Scaling
Stateless gateway and registry read replicas scale horizontally; task state in partitioned store by task id; async queue absorbs bursts with priority lanes; per-tenant rate limits in tokens and tasks; regional cells for data residency and blast-radius isolation; model/tool capacity managed per pool with queue-wait autoscaling. Bottlenecks to watch: gateway connection fan-out, trace ingestion volume (tail sampling), registry consistency for permission changes (strong consistency for revocation, eventual for discovery metadata).

## Traps
- Agents holding downstream credentials directly, bypassing gateway policy and audit.
- Delegation without attenuation: subagents inherit full authority, one injection owns the chain.
- No budgets in runtime; runaway recursion discovered via invoice.
- Registry as documentation only — capability/permission changes unversioned and unapproved.
- Tracing that breaks at agent boundaries, making cross-agent failures undebuggable.
- Confirmation gates without parameter display, training rubber-stamping.

## Interview follow-ups
**Q: Rogue/compromised agent — containment?** A: Kill switch per agent identity, revoke its grants at gateway (immediate), quarantine tenant if needed, audit its delegation/tool history, rotate credentials it touched.
**Q: Cross-vendor trust?** A: Signed agent cards, mTLS identity, scoped/attenuated grants, data-classification ceilings, contractual + technical controls; external agents get narrower scopes and read-only defaults.
**Q: Runaway cost prevention?** A: Per-task/team budgets enforced in runtime, depth/fan-out limits, anomaly alerts on spend velocity, hard stops.
**Q: Migrating a monolith agent onto the platform?** A: Wrap as a registered agent first (identity, tracing, gateway tools), then extract subagents incrementally behind the same task API.
**Q: Gateway as single point of failure?** A: Stateless replicated gateway, regional cells, cached policy with safe defaults, bypass only for pre-approved read-only paths if at all.

## Rubric
Strong answers: clear trust model (identity, attenuated delegation), gateway-mediated tools with pinned definitions, runtime budgets, end-to-end tracing/evals, containment/kill switches, quantified scale and cost, and explicit alternatives. Weak answers: agent framework features without identity/policy/accounting, or protocols named without lifecycle and failure handling.

## 60–90 second closing
"The platform owns trust and accounting; agents own task logic. Agents register with signed cards and workload identity, delegate via A2A with attenuated, expiring grants and depth/budget limits, and reach tools only through an MCP gateway that pins tool definitions, brokers credentials, validates arguments and gates irreversible actions. Every task gets one trace tree, a hard budget and an audit chain, so cost and accountability are attributable per team. Kill switches and quarantine contain a rogue agent in minutes. Start monolith if you have one team and one trust boundary; adopt the platform when composition, mixed trust and state-changing tools make central policy worth its overhead."

## Primary sources


- Model Context Protocol, Architecture overview (host/client/server, `server/discover`, deprecations): https://modelcontextprotocol.io/docs/draft/learn/architecture
- Model Context Protocol Blog, The 2026-07-28 Specification (stateless core, MRTR, Tasks extension, CIMD/DCR, deprecations): https://blog.modelcontextprotocol.io/posts/2026-07-28/
- Agent2Agent Protocol Specification (latest released 1.0.0; Agent Card, operations, bindings, task states): https://a2a-protocol.org/dev/specification/
- Agent2Agent Protocol Specification 0.3.0 (legacy method/state names, for migration contrast): https://a2a-protocol.org/v0.3.0/specification/
- AWS Documentation, Amazon Bedrock AgentCore overview (Harness, Runtime, Gateway, MCP/A2A): https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/what-is-bedrock-agentcore.html
- Google Cloud Documentation, Gemini Enterprise Agent Platform name changes (Vertex AI -> Agent Platform, Agent Engine -> Agent Runtime, Vertex AI Search -> Agent Search, Vector Search 2.0 -> Agent Retrieval): https://cloud.google.com/gemini-enterprise-agent-platform/vertex-ai-name-changes
- Microsoft Learn, Microsoft Foundry capability reference (models, agents, observability, guardrails): https://learn.microsoft.com/en-us/azure/foundry/concepts/capability-reference

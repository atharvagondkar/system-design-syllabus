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

## Deep dive — derivations, edge cases and decision rules

### Fan-out arithmetic and budget enforcement
Multi-agent cost is a branching process. If each agent spawns $f$ children to depth $d$, worst-case node count is $(f^{d+1}-1)/(f-1)$. With $f=4$ and $d=3$, that is $85$ agent executions from one root task, before retries. Average fan-out hides the tail: a mean of $1.8$ children with occasional $12$-child bursts determines budget breaches and queue saturation. Platform limits must therefore bind nodes, depth, tool calls, tokens, wall time, and spend simultaneously; any single limit leaves another dimension to explode.

$$
N_{max}=\frac{f^{d+1}-1}{f-1},\qquad
\text{task cost}=\sum_{nodes}(\text{model}+\text{tool}+\text{retrieval})
$$

Gateway latency also compounds. If a task makes $25$ tool calls and the gateway adds $20$ ms each serially, added latency is $500$ ms; parallel calls hide some of it, but policy checks on the critical path still accumulate. Budgeting gateway overhead per task, not per call, exposes designs that look cheap locally.

### A second example: insurance underwriting platform
Hypothetical: $60{,}000$ underwriting tasks/day delegate to document, risk, pricing, and compliance agents. Mean executions per task are $7$, model calls $11$, tool calls $16$, and average cost USD 0.42, giving USD $25{,}200$/day. The p99 task uses $38$ executions and costs USD 3.10 because ambiguous documents trigger repeated retrieval. Sensitivity: if document ambiguity rises from $8\%$ to $20\%$ after a new broker uploads scanned forms, mean cost rises to an estimated USD 0.58 and daily spend to USD $34{,}800$, a $38\%$ increase without any traffic growth. A per-task hard cap of USD 2 would truncate the p99 tail but also fail legitimately complex risks; tiered caps by premium band solve this better, with USD 0.75 for small policies and USD 6 for large commercial risks. If external partner agents add $300$ ms per delegation and tasks average five delegations, user-visible latency grows $1.5$ seconds unless calls parallelise or partners are reserved for high-value segments.

Containment speed is measurable: revoking an agent identity should stop new delegations within seconds, while in-flight tasks need quarantine semantics that prevent further state-changing tools but preserve evidence.

### Edge cases
Circular delegation between two agents can satisfy depth limits while looping through fresh task IDs unless lineage is tracked. Capability search may reveal existence of sensitive agents to unauthorised tenants. Partner agents can return plausible but poisoned intermediate results that downstream agents treat as verified. Registry approval may lag emergency agent versions, encouraging direct connections. Cost attribution fails when shared retrieval or judge calls are booked to platform overhead instead of tasks.

### Decision rules
If worst-case branching can exceed $50$ executions, then enforce node and spend caps in runtime before launch. If p99 task cost exceeds $5\times$ mean cost, then tier budgets by task value rather than using one cap. If gateway overhead exceeds $10\%$ of p95 task latency, then cache policy and parallelise checks. If an agent cannot be revoked within $60$ seconds, then restrict it to read-only tools. If fewer than five agents share one trust boundary, then prefer a monolith and revisit platform investment later.

Platform adoption needs migration economics. Teams will bypass shared identity, budgets, and tracing if onboarding takes weeks or latency penalties are unexplained. Provide templates, local development modes with production-like policy, and dashboards showing cost and failure by agent version from day one. Versioning contracts between agents matters as much as tool schemas: capability changes, input changes, and deprecation windows should be explicit, with compatibility tests in the registry. Regional cells should be rehearsed for data residency and blast-radius isolation, including whether delegations can cross cells. A platform that cannot explain a task's cost, authority, and outcome in one view has not finished its core job.

Success metrics should include task completion, cost per successful outcome, delegation failure, containment time, and developer onboarding time, reviewed together so platform safety does not quietly destroy adoption.

### Sources
- [Agent2Agent Protocol specification](https://a2a-protocol.org/dev/specification/)
- [Model Context Protocol architecture](https://modelcontextprotocol.io/docs/draft/learn/architecture)

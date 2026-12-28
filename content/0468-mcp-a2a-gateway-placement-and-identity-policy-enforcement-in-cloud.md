---
title: MCP/A2A gateway placement and identity/policy enforcement in cloud
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 468
---

## Definition

An MCP/A2A gateway is the controlled entry point through which agents discover and call tools (MCP, Model Context Protocol) and other agents (A2A, Agent2Agent protocol). Placement means deciding where that gateway runs, central platform account, per-region, per-customer VPC, or sidecar beside the agent, and identity/policy enforcement means authenticating the agent and the human on whose behalf it acts, authorising each tool call, and auditing it. In cloud deployments the gateway typically sits in a hub account or shared VPC, fronted by the cloud load balancer, with private connectivity to tool backends.

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           |     MCP/A2A gateway placement and      |
           |  identity/policy enforcement in cloud  |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

Tools are where agents stop talking and start doing: reading databases, sending email, moving money. The gateway is the checkpoint where "the model asked for it" becomes "policy allowed it." Without it, every agent holds its own tool credentials, policy is reimplemented per team, and audit is archaeology across logs. With it, one place answers who called what, with whose authority, and whether the call was within budget and scope.

## How it works / Formal theory

The request path: agent presents a token identifying itself and, via delegation claims, the end user; gateway validates audience and expiry, looks up the tool registry, checks policy (allowed tools for this agent/user/data class, argument constraints, rate and cost budgets), then forwards to the tool server over private networking, injecting short-lived downstream credentials so tool servers never see the user's raw token. Responses are filtered for size and sensitive fields, logged with trace IDs, and metered.

Placement trades latency, blast radius, and data residency:

```text
added_latency   = network hops to gateway + auth/policy check (cache to ~ms)
blast_radius    = agents affected if gateway or its policy store fails
residency       = tool data must not transit regions the data class forbids
```

Central gateway: consistent policy, one audit trail, but a regional outage or data-residency rule can block distant agents. Regional gateways with centrally authored, locally cached policy: better latency and residency, more moving parts. Sidecar or in-process enforcement: lowest latency, weakest separation, policy tampering risk if the agent is compromised. A2A adds agent-to-agent calls: the gateway verifies agent cards, scopes which agents may delegate to which, and prevents delegation loops and privilege amplification, where agent A asks agent B to do what A itself may not.

Identity specifics: OAuth 2.1-style flows for MCP, audience-bound tokens so a token minted for one server cannot be replayed at another, no token passthrough to downstream services, and workload identity (IAM roles, managed identities, service accounts) for the gateway itself.

## Worked example

Hypothetical: a bank runs agents in three regions. A single central gateway would route tool calls containing customer data across regions, violating residency, and add 80 ms per call across a 12-tool workflow, nearly a second of pure gateway latency. Design: regional gateways in each region's hub VPC, policy bundles authored centrally and pushed as signed, versioned artifacts cached locally, audit logs shipped to a central SIEM with content redacted. Tool servers accept calls only from the gateway's workload identity. A2A delegation between the servicing agent and payments agent requires a scoped token naming both agents and a transaction limit, enforced at the gateway, not trusted from the requesting agent.

## Comparisons & trade-offs

| Placement | Latency | Policy consistency | Residency | Failure domain |
|---|---|---|---|---|
| Central gateway | Highest for distant regions | Strongest | Hard for regulated data | Global |
| Regional gateways, central policy | Low | Strong via pushed bundles | Per-region | Regional |
| Per-customer VPC gateway | Low, private | Versioned rollouts | Strongest | One customer |
| Sidecar / library | Lowest | Weakest, drift-prone | Local | One agent |

Regional gateways with signed policy bundles are the usual enterprise answer; per-customer placement appears in forward-deployed and regulated contexts.

## Failure modes & traps

- Token passthrough: forwarding the user's token to tool servers, letting a compromised tool replay it elsewhere.
- Confused deputy: gateway uses its own broad credentials for every call, so any agent that reaches it inherits full tool access.
- Policy checked at discovery time but not per call, so revoked access keeps working through cached tool lists.
- Argument-level policy missing: agent allowed to call `refund` but not capped by amount or account ownership.
- Gateway as single point of failure with no cached-policy degraded mode.
- Audit logs containing full tool arguments with customer PII, creating a new sensitive data store.

## Interview follow-ups

**Q: Why a gateway instead of direct tool calls?** A: One enforcement point for identity, per-call authorisation, budgets, audit, and credential brokering, instead of per-agent reimplementation.

**Q: Where do you place it?** A: Regionally in hub VPCs for latency and residency, with centrally authored signed policy bundles cached locally; per-customer VPC for regulated deployments.

**Q: How do you prevent privilege amplification via A2A?** A: Scoped delegation tokens naming both agents and limits, enforced at the gateway; the delegate never exceeds the delegator's authority.

**Q: What identity does the tool server see?** A: Short-lived downstream credentials minted by the gateway for that call, not the user's raw token; audience-bound to that server.

**Q: Gateway down: fail open or closed?** A: Closed for state-changing tools, with cached policy allowing read-only degradation only where risk assessment permits.

## Deep dive — derivations, edge cases and decision rules

### Policy checks are a queueing problem

A gateway adds service time to every tool call, so size it like any other tier. If agents generate $\lambda$ tool calls per second and one gateway replica evaluates policy in mean time $t_p$ seconds, utilisation per replica with $c$ replicas is

$$
\rho=\frac{\lambda t_p}{c},\qquad W_q \approx \frac{\rho}{1-\rho}\,t_p
$$

using a rough single-server approximation for waiting time $W_q$. Suppose $\lambda=4{,}000$ calls per second and policy evaluation, including token validation and a cached policy lookup, takes $1.5$ ms. Offered load is $6$ Erlangs; with $c=10$ replicas, $\rho=0.6$ and queueing delay stays near $2.25$ ms. Remove caching so each check calls a remote policy store at $12$ ms, and offered load becomes $48$ Erlangs: the same ten replicas saturate completely, queues explode, and agents time out although tool backends are idle. The lesson is that policy locality is a capacity feature. Signed bundles cached in memory, token validation with locally cached signing keys, and argument checks compiled to fast predicates keep $t_p$ in low milliseconds; per-call remote lookups convert the gateway into the system bottleneck.

### A second deployment: retail order agents

Imagine a retailer whose shopping and returns agents make $9$ tool calls per completed task and handle $25$ tasks per second at seasonal peak, giving $\lambda=225$ calls per second. Each call carries about $3$ KB of arguments and $18$ KB of results, so gateway throughput is roughly $4.7$ MB per second, modest for bandwidth but relevant for logging: full argument and result capture would write about $410$ GB daily. Redacting payloads and logging hashes plus metadata at $400$ bytes per call cuts that to about $7.8$ GB daily, a fiftyfold reduction that also shrinks breach exposure. Sensitivity: if a new recommendation tool returns $180$ KB of product data per call, result traffic rises tenfold for that tool and response-size filtering becomes mandatory; truncating to the top $20$ items with identifiers, letting the agent fetch details selectively, restores the original profile. If task rate doubles instead, policy replicas scale linearly, but downstream inventory APIs with a $300$ request-per-second quota become the binding limit, so gateway rate limits must be set from tool quotas, not gateway capacity.

### Edge cases in enforcement

Clock skew breaks token expiry checks across regions; allow a small, documented leeway and monitor skew rather than widening validity silently. Policy bundle rollouts can split the fleet, with two regions enforcing different refund caps during propagation; version every decision in the audit record so discrepancies are explainable. Tool discovery is an attack surface: a malicious or compromised tool server advertising a familiar name with broader arguments must be pinned by identity and schema hash. A2A delegation chains need depth limits, because $A\to B\to C$ loops can burn budget while each individual hop looks authorised. Streaming tool results complicate response filtering, since sensitive fields may arrive after early chunks have already reached the agent.

### Enforcement thresholds

- If policy evaluation p95 exceeds $5$ ms, then move policy and signing keys into local cache before adding gateway replicas.
- If gateway utilisation at peak exceeds $\rho=0.7$, then scale replicas or shed low-priority batch agents; queueing delay grows nonlinearly beyond that point.
- If a tool response exceeds $64$ KB, then require pagination or field selection at the gateway rather than forwarding raw payloads.
- If delegation depth would exceed $3$ hops, then deny the call and require the originating agent to act directly.
- If policy bundle versions differ across regions for more than $10$ minutes, then freeze state-changing tools in the lagging region.

Regional failover deserves rehearsal with real tokens: when traffic shifts, cached signing keys, policy bundles, and tool connections must already exist in the receiving region, otherwise the first minutes after failover combine cold caches with peak load and produce the very latency spike the design was meant to avoid.

### Sources

- [Configure Model Armor on a gateway](https://cloud.google.com/gemini-enterprise-agent-platform/govern/configure-model-armor)
- [Model Context Protocol architecture](https://modelcontextprotocol.io/docs/draft/learn/architecture)

## Cheat sheet

- Gateway = authn, per-call authz, budgets, credential brokering, audit.
- Regional placement + signed central policy bundles is the enterprise default.
- No token passthrough; audience-bound, short-lived downstream credentials.
- Policy on arguments and amounts, not just tool names.
- A2A delegation must never amplify privilege.

## Primary sources


- AWS Documentation, Amazon Bedrock AgentCore overview (Harness, Runtime, Gateway, MCP/A2A): https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/what-is-bedrock-agentcore.html
- AWS Documentation, Agentic AI Lens guardrails/evaluations (Bedrock Guardrails, AgentCore Evaluations/Observability): https://docs.aws.amazon.com/wellarchitected/latest/agentic-ai-lens/agentsec04-bp01.html
- Google Cloud Documentation, Gemini Enterprise Agent Platform name changes (Vertex AI -> Agent Platform, Agent Engine -> Agent Runtime, Vertex AI Search -> Agent Search, Vector Search 2.0 -> Agent Retrieval): https://cloud.google.com/gemini-enterprise-agent-platform/vertex-ai-name-changes
- Google Cloud Documentation, Configure Model Armor on a gateway (Agent Gateway guardrails): https://cloud.google.com/gemini-enterprise-agent-platform/govern/configure-model-armor
- Microsoft Learn, Microsoft Foundry capability reference (models, agents, observability, guardrails): https://learn.microsoft.com/en-us/azure/foundry/concepts/capability-reference
- Microsoft Learn, What is Foundry IQ? (Azure AI Search is now Foundry IQ; agentic retrieval): https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/what-is-foundry-iq
- Model Context Protocol, Architecture overview (host/client/server, `server/discover`, deprecations): https://modelcontextprotocol.io/docs/draft/learn/architecture
- Model Context Protocol Blog, The 2026-07-28 Specification (stateless core, MRTR, Tasks extension, CIMD/DCR, deprecations): https://blog.modelcontextprotocol.io/posts/2026-07-28/
- Agent2Agent Protocol Specification (latest released 1.0.0; Agent Card, operations, bindings, task states): https://a2a-protocol.org/dev/specification/
- Agent2Agent Protocol Specification 0.3.0 (legacy method/state names, for migration contrast): https://a2a-protocol.org/v0.3.0/specification/

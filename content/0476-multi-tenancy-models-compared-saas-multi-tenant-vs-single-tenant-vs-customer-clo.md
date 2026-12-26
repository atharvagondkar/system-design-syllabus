---
title: Multi-tenancy models compared: SaaS multi-tenant vs single-tenant vs customer-cloud
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 476
---

## Definition

Multi-tenancy models describe how customers share a system. SaaS multi-tenant: all customers run on shared application and often shared database infrastructure, isolated logically by tenant identifiers and authorisation. Single-tenant: each customer gets a dedicated application instance and data store, operated by the vendor in the vendor's cloud. Customer-cloud (forward-deployed): the software runs in the customer's own account or premises. The models trade unit cost and operational simplicity against isolation, customisation, data control, and blast radius.

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           | SaaS multi-tenant vs single-tenant vs  |
           |             customer-cloud             |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

Tenancy is a decision about what customers share: compute, data, failure, and fate. Sharing everything makes marginal customers nearly free and upgrades instant, but one tenant's traffic spike or one isolation bug affects everyone. Dedicating everything makes each customer a snowflake fleet to patch and pay for. Most mature products run a spectrum: shared control plane, pooled data plane for standard customers, dedicated cells for large or regulated ones, and customer-cloud deployment where the deal requires it.

## How it works / Formal theory

Isolation must be enforced at every layer: authentication resolves tenant identity, every query carries tenant scope, caches and queues partition by tenant, rate limits and quotas are per tenant, and background jobs cannot cross tenant boundaries. Database patterns range from shared schema with tenant_id columns and row-level security, through schema-per-tenant, to database-per-tenant, trading operational simplicity for isolation and per-tenant restore.

Unit economics and risk maths:

```text
shared_cost_per_tenant   = platform_cost / tenant_count + marginal_usage
dedicated_cost_per_tenant = instance + storage + ops_time_per_install
blast_radius              = tenants affected by one failure or isolation bug
noisy_neighbour_risk      = P(one tenant saturates shared resource) x impact
```

Cell-based architecture bounds blast radius in shared models: tenants are partitioned into cells, each a full stack slice serving a subset, so a cell failure or bad deploy affects only its tenants and upgrades roll cell by cell. Shuffle sharding assigns each tenant a random subset of shared workers so two tenants rarely share all resources. Customisation pressure is the other force: per-tenant configuration is cheap, per-tenant code branches destroy the shared model's economics and must be refused or priced as single-tenant.

## Worked example

Hypothetical: a B2B AI assistant serves 2,000 small customers on shared multi-tenant infrastructure at a platform cost of $60k monthly, about $30 per tenant before usage. Twenty enterprise customers require data isolation and custom retention; they move to dedicated cells at roughly $2,500 monthly each, priced into enterprise contracts. Three regulated customers require deployment in their own cloud; those installs cost the most to operate and are priced accordingly with annual upgrade windows. One codebase, three tenancy tiers, with tenant context enforced identically in all of them. The tiering is a pricing and risk decision made explicit, not an accident of sales promises.

## Comparisons & trade-offs

| Model | Unit cost | Isolation | Upgrade speed | Customisation | Fits |
|---|---|---|---|---|---|
| Shared multi-tenant | Lowest | Logical, must be proven | Instant, all at once | Configuration only | SMB, standard product |
| Cell-based pooled | Low-medium | Bounded blast radius | Rolling per cell | Configuration only | Scale SaaS with reliability needs |
| Single-tenant vendor cloud | High per customer | Physical per customer | Fleet rollout | Moderate | Enterprise isolation demands |
| Customer-cloud | Highest ops cost | Customer boundary | Customer schedule | Highest | Regulated, data-sovereign deals |

Moving right buys isolation and control with operational cost; the product must price each tier to match.

## Failure modes & traps

- Tenant isolation enforced in the application but bypassed by caches, search indexes, analytics exports, or background jobs missing tenant scope.
- Noisy neighbour: one tenant's batch job saturates shared database or model quota for everyone.
- Per-tenant code branches quietly converting a shared product into hundreds of forks.
- Single-tenant fleet with no automation, so patching 200 installs takes a quarter.
- Cross-tenant data in logs, traces, and eval datasets, leaking through the observability layer.
- Pricing single-tenant or customer-cloud deals at SaaS margins.

## Interview follow-ups

**Q: How do you enforce tenant isolation?** A: Tenant identity from auth, tenant scope on every query, cache, queue, and job, row-level security as defence in depth, and isolation tests in CI.

**Q: Shared schema versus database per tenant?** A: Shared schema is cheapest and simplest with row-level security; database-per-tenant buys isolation and per-tenant restore at fleet operations cost; schema-per-tenant sits between.

**Q: How do cells help multi-tenancy?** A: Partition tenants across independent stack slices to bound blast radius and roll upgrades gradually while keeping shared economics.

**Q: When is customer-cloud worth it?** A: When regulation or data control requires it and pricing covers fleet operations; it is a tier, not the default.

**Q: How do you stop noisy neighbours?** A: Per-tenant quotas and rate limits, resource partitioning or shuffle sharding, and admission control that sheds batch before interactive traffic.

Data residency and deletion cut across every model: shared tenants need provable per-tenant export and erasure from shared tables, indexes, and backups, while dedicated and customer-cloud tiers need the same proof within their boundary. Designing tenant-scoped deletion from the first schema decision is far cheaper than retrofitting it when the first enterprise customer or regulator asks for evidence.

## Cheat sheet

- Tenancy = what customers share: compute, data, failure, fate.
- Enforce tenant scope at every layer, including caches, jobs, logs.
- Cells bound blast radius; shuffle sharding dilutes noisy neighbours.
- Price isolation tiers to their real operating cost.
- Configuration per tenant yes; code branches per tenant no.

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

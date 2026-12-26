---
title: Forward-deployed architecture: deploying into the customer's cloud account/VPC
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 472
---

## Definition

Forward-deployed architecture is delivering your product inside the customer's cloud account or VPC rather than as a multi-tenant SaaS. The vendor supplies software, deployment automation, and often embedded engineers; the customer supplies the account, network, identity, and data. Variants include a dedicated vendor-managed account per customer, deployment into a customer-owned subscription/project, and fully air-gapped on-premises installs. The architecture must assume restricted permissions, customer-controlled networking and keys, and an upgrade and support model that works without vendor access to customer data.

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           |  deploying into the customer's cloud   |
           |              account/VPC               |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

SaaS asks the customer to trust your environment; forward deployment asks you to operate inside theirs. That inverts many defaults: you cannot assume internet egress, admin rights, your chosen regions, or even visibility into logs when something breaks. In exchange, data never leaves the customer's boundary, which unlocks regulated industries and large enterprises whose security review would otherwise end the deal. The engineering challenge is building one product that installs like an appliance and upgrades like a service.

## How it works / Formal theory

Design for a deployment unit: versioned artifacts (container images, Helm charts or Terraform modules), a declarative configuration surface for customer-specific values, and an installer that validates prerequisites before mutating anything. Identity: the product runs under customer-issued workload identity with least-privilege roles the customer can inspect; vendor support access is break-glass, time-boxed, and customer-approved. Networking: private endpoints for data services, no inbound internet requirement, egress allow-listed to specific vendor endpoints for licensing and updates, or fully offline with signed bundles.

Operability without data access requires telemetry design:

```text
supportability = health signals + redacted logs + version/config inventory
               + customer-runnable diagnostics bundle
upgrade_safety = preflight checks + backward-compatible migrations + rollback path
fleet_view     = per-customer version, config drift, health (metadata only)
```

Database migrations must be expand-and-contract because rollback across a destructive schema change is impossible. Configuration drift is inevitable, so the installer should be idempotent and able to report drift between declared and actual state. Multi-version reality: customers upgrade on their schedule, so support windows, security patch backports, and feature flags per version are product requirements, not afterthoughts. Licensing and usage metering must function offline or through the restricted egress path, with tamper-evident local records.

## Worked example

Hypothetical: an AI document-processing vendor deploys into a hospital group's Azure subscription. The product installs via Terraform into a dedicated resource group and VNet, uses the customer's Entra ID for user auth, customer-managed keys in their Key Vault, and private endpoints to storage and the model endpoint inside the subscription. No document content leaves; the only egress is a weekly signed licence check and optional redacted health metrics the customer can disable. Upgrades are delivered as versioned bundles the customer's team applies in a change window, with preflight checks verifying quota, key access, and backup completion. When an incident occurs, the customer runs a diagnostics command producing a redacted bundle; vendor engineers debug from that, not from live access.

## Comparisons & trade-offs

| Model | Data boundary | Vendor ops burden | Customer burden | Fits |
|---|---|---|---|---|
| Multi-tenant SaaS | Vendor cloud | Lowest per customer | Minimal | Standard products, fast iteration |
| Single-tenant vendor account | Vendor cloud, isolated | Medium | Low | Isolation without customer ops |
| Customer cloud/VPC | Customer account | High: fleet of installs | Approvals, networking, upgrades | Regulated, data-sensitive enterprise |
| Air-gapped on-premises | Customer facility | Highest | Hardware, manual updates | Defence, critical infrastructure |

Each step toward the customer buys trust and deal access with operational complexity and slower rollout of fixes.

## Failure modes & traps

- Assuming SaaS defaults: public endpoints, vendor-held keys, or always-on vendor admin access that the customer's policy forbids.
- Snowflake installs: per-customer manual tweaks that make every upgrade a bespoke project.
- Destructive migrations with no rollback, stranding a customer mid-upgrade.
- Support model requiring log access the contract prohibits; diagnostics must be customer-runnable and redacted.
- Version sprawl with no support-window policy, so security patches must be backported forever.
- Quota and capacity surprises in the customer account, especially GPU and model-endpoint limits nobody requested.

## Interview follow-ups

**Q: Why deploy into the customer's VPC at all?** A: Data residency, regulatory, or trust requirements that SaaS cannot meet; it unlocks deals at the cost of operating a fleet of installs.

**Q: How do upgrades work without vendor access?** A: Versioned signed bundles, preflight checks, expand-and-contract migrations, customer-applied in change windows, with rollback paths.

**Q: How do you support a system you cannot see?** A: Redacted health telemetry the customer controls, customer-runnable diagnostics bundles, and version/config inventory as metadata.

**Q: How do you prevent snowflake installs?** A: One deployment unit with declarative configuration for customer values; drift detection; no manual per-customer changes.

**Q: Identity model?** A: Customer-issued workload identity with inspectable least-privilege roles; vendor access break-glass, time-boxed, approved, and audited.

Fleet visibility deserves its own design: a vendor-side registry recording each installation's version, configuration hash, health status, and support window, containing metadata only and no customer content. Without that registry, security patching becomes guesswork about which customers run the vulnerable build, and end-of-life notices reach the wrong people. With it, the vendor can prioritise outreach, prove patch coverage to auditors, and plan backports from data rather than anecdotes from account teams.

## Cheat sheet

- Forward-deployed = your software, customer's account, keys, network, rules.
- One versioned deployment unit; declarative config; idempotent installer.
- Expand-and-contract migrations; rollback always possible.
- Diagnostics customer-runnable and redacted; support without data access.
- Plan version support windows and patch backports from day one.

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

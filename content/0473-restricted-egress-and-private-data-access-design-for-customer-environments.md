---
title: Restricted-egress and private-data-access design for customer environments
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 473
---

## Definition

Restricted-egress design assumes a deployment may not call the public internet, or may call only an allow-listed set of endpoints, while private-data-access design ensures the product reaches customer data through private networking with customer-controlled identity and keys. Together they define how software operates inside a customer environment without exfiltrating data or depending on external services: private endpoints for cloud services, VPC/VNet peering or PrivateLink-style connections, egress proxies with domain allow-lists, and data access via scoped roles rather than copied datasets.

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           |  Restricted-egress and private-data-   |
           |       access design for customer       |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

Security teams think in terms of paths: if the software can reach the internet, a bug or compromise can send data there; if it cannot, whole classes of exfiltration and command-and-control die by construction. Designing for restricted egress forces every external dependency to justify itself. Model APIs, package registries, licence servers, telemetry endpoints, and even DNS resolution become explicit decisions with named endpoints, rather than ambient assumptions inherited from SaaS development.

## How it works / Formal theory

Inventory every outbound dependency and classify it: eliminate, mirror inside, allow-list, or make optional. Container images and packages come from a customer-side registry mirror populated through a controlled sync. Model access uses private endpoints to the cloud's model service inside the customer boundary, or self-hosted models where even that is too much. Telemetry becomes store-and-forward with customer review, or is disabled. DNS is private, with split-horizon zones so internal names never leak to public resolvers.

Enforcement layers:

```text
network:  private subnets, no internet gateway route, egress firewall/proxy allow-list
identity: scoped workload roles, short-lived credentials, customer-managed keys
data:     private endpoints, row/column-level authorisation, query audit logging
verify:   egress logs reviewed, canary destinations alert if ever contacted
```

Private data access patterns: read through customer-owned views or APIs that enforce row-level security, rather than bulk-copying tables into the product's store; where copies are necessary, encrypt with customer keys, set retention, and prove deletion. For AI workloads, retrieval indexes and prompt logs are data copies and must be treated as such, with the same residency and retention rules as source documents. Break-glass support access is separate from product egress and separately audited.

## Worked example

Hypothetical: an analytics agent deploys in a retailer's AWS account with no internet egress. Images sync nightly from the vendor registry into the retailer's ECR through a one-way replication job the retailer controls. The model is reached via a Bedrock VPC endpoint; the agent queries the warehouse through a private endpoint using a read-only role scoped to approved schemas, with query logging to the retailer's SIEM. Licence validation uses a signed file renewed monthly. Telemetry is a weekly aggregate report the retailer reviews before sending. An egress firewall denies everything else, and an alert fires if any workload attempts a non-allow-listed destination, turning policy into a monitored signal.

## Comparisons & trade-offs

| Egress posture | Dependencies allowed | Operational cost | Assurance |
|---|---|---|---|
| Open internet | Any SaaS/API | Lowest | Lowest; exfiltration path exists |
| Allow-listed egress proxy | Named vendor endpoints | Medium; list maintenance | High if enforced at network layer |
| Private endpoints only | Cloud services inside boundary | Medium-high; mirroring needed | Very high |
| Fully air-gapped | None; manual bundles | Highest; update lag | Highest |

The right posture is the strictest one the product can operate under without breaking its update and support story; promising air-gap and then needing weekly cloud calls is worse than an honest allow-list.

## Failure modes & traps

- Hidden dependencies: package installs at runtime, public DNS, NTP, certificate revocation checks, or a library phoning home for updates.
- Allow-list enforced in application config rather than network policy, so a compromise bypasses it.
- Data copies forgotten: vector indexes, caches, prompt logs, and backups outside the retention and deletion design.
- Over-scoped data roles granting the product every schema when it needs three views.
- Egress logs unmonitored, so denied-connection attempts, the earliest compromise signal, are invisible.
- Update path so manual that security patches lag months behind.

## Interview follow-ups

**Q: How do you design for no internet egress?** A: Inventory dependencies; mirror artifacts inside, use private endpoints for cloud services, signed licence files, store-and-forward telemetry, and enforce with network policy, not app config.

**Q: What counts as a data copy in an AI product?** A: Vector indexes, embedding stores, prompt and trace logs, caches, and backups; all inherit residency, retention, and deletion rules.

**Q: How should the product access customer data?** A: Through scoped, read-only roles and customer-owned views or APIs with row-level security and query audit, minimising bulk copies.

**Q: Allow-list versus air-gap?** A: Allow-list named endpoints through an egress proxy when updates and licensing need a path; air-gap only when the product truly operates offline and patch lag is acceptable.

**Q: How do you verify egress policy works?** A: Deny-by-default firewall, logged denials with alerting, and periodic tests attempting non-allow-listed destinations from workloads.

Time and name services are easy to forget: workloads still need trustworthy NTP, private DNS resolution, and certificate renewal inside the boundary, so the design includes internal time sources, split-horizon DNS zones, and a private certificate authority or pre-provisioned certificates with monitored expiry. A restricted-egress deployment that fails because certificates expired and renewal required the internet has confused strictness with fragility.

## Deep dive — derivations, edge cases and decision rules

### Mirror freshness versus bandwidth

Restricted egress turns artifact distribution into a synchronisation budget. If the internal registry mirror must receive $D$ GB of changed images weekly over a link or transfer window allowing $B$ Mbps for $H$ hours, feasibility requires

$$
\frac{8D}{3600\,H} \le B \quad\text{(Mbps)},\qquad T_{sync}=\frac{8D}{B}\ \text{seconds}
$$

A platform with $14$ container images averaging $1.9$ GB, rebuilt weekly with $35\%$ layer churn, changes about $9.3$ GB weekly. Over a $25$ Mbps allow-listed path that transfers in roughly $50$ minutes, fine for a nightly window. Sensitivity: adding a self-hosted model of $140$ GB changes the picture completely; even at $100$ Mbps the initial transfer needs about $3.1$ hours, and monthly model updates of similar size collide with change freezes. Delta updates, quantised weights, or shipping the model on encrypted media for first install become architectural choices, not optimisations. The same arithmetic governs log export: verbose agent traces at $60$ GB daily cannot leave through a $10$ Mbps reviewed channel, which caps at about $108$ GB daily before overhead and would consume most of it, forcing summarisation at source.

### A second environment: pharmaceutical research platform

Imagine a drug-discovery agent inside a pharmaceutical company's Azure tenant, reaching literature and compound data through private endpoints, with no public internet route. Research queries average $1{,}900$ daily, each retrieving about $40$ documents of $60$ KB, so internal retrieval traffic is roughly $4.6$ GB daily, trivial beside the compound database scans behind it. The sensitive flow is outbound: scientists want weekly exports of aggregated findings, reviewed by data governance, capped at $50$ MB per export. Designing the product around that cap means aggregation and redaction happen inside, with export manifests listing every field. Sensitivity: if query volume grows tenfold through automation, private-endpoint throughput still holds, but per-query audit logging at $25$ KB per query reaches $475$ MB daily and retention of seven years implies about $1.2$ TB of audit data, which must be budgeted and lifecycle-managed. If a new external literature source is approved, it enters through a one-way ingestion staging area with malware scanning, not by opening egress from the agent subnet.

### Subtle leaks and breakages

DNS tunnelling and overly permissive resolver forwarding can exfiltrate data in query names even when HTTP egress is denied, so resolver logs deserve the same review as firewall logs. Certificate revocation checks, licence beacons in third-party libraries, and crash-reporting SDKs create hidden dependencies that either fail noisily or, worse, succeed through an overlooked path. Private endpoints shift failure modes to DNS: a misconfigured private zone silently routes traffic to public endpoints or nowhere. Backup replication to another region may violate residency even when primary processing is compliant. Support screen-sharing sessions can become an unmonitored data channel unless contractually and technically constrained.

### Egress thresholds

- If weekly artifact churn cannot sync inside the approved window at $70\%$ of link capacity, then adopt delta updates or reduce image count before go-live.
- If denied-egress attempts exceed a baseline of a few per day, then investigate as a security signal rather than tuning the allow-list reflexively.
- If audit and trace volume would exceed the reviewed export channel, then summarise and redact inside the boundary by design.
- If a dependency requires public DNS, revocation, or telemetry endpoints, then mirror or disable it explicitly in the deployment manifest.
- If private-endpoint DNS resolution is not tested from every subnet, then block release; silent public routing is a residency breach.

Key management follows the same boundary logic: customer-held keys with rotation tested inside the account prevent a vendor-side compromise from decrypting stored data, but they also create a failure mode where key-policy mistakes lock the product out of its own database, so break-glass key recovery must be rehearsed with the customer present.

### Sources

- [AWS PrivateLink VPC endpoints](https://docs.aws.amazon.com/vpc/latest/privatelink/vpc-endpoints.html)
- [Google Cloud VPC Service Controls overview](https://cloud.google.com/vpc-service-controls/docs/overview)

## Cheat sheet

- Classify every outbound dependency: eliminate, mirror, allow-list, optional.
- Enforce egress at the network layer; monitor denied attempts.
- Private endpoints + scoped roles + customer keys for data access.
- Indexes, logs, and caches are data copies with retention duties.
- Strictest operable posture beats promised air-gap with hidden calls.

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

---
title: Data residency, sovereignty and compliance architecture
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 454
---
# Data residency, sovereignty and compliance architecture

> 18.5 Reliability, DR, compliance & FinOps · Priority P0

## Definition

Data residency and sovereignty architecture ensures data is stored, processed and accessed only in approved jurisdictions, under the right legal control: region pinning, encryption with customer-held keys, access restrictions by geography/personnel, and evidence for regulators (GDPR, India DPDP, sector rules for finance/health, government sovereignty frameworks).

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           |    Data residency, sovereignty and     |
           |        compliance architecture         |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

Residency is where data sits; sovereignty is who can compel access to it. A design can satisfy one and fail the other — data in an EU region operated by a provider subject to foreign lawful-access laws raises sovereignty questions that encryption and key custody are meant to answer.

## How it works

Control layers:
- **Region and service pinning**: deploy only in approved regions, enforced by policy (SCPs, org policies, Azure Policy allowed locations); verify each service's data-residency commitments — some control planes, support tooling, telemetry or AI services process data globally even when storage is regional. Data-residency matrices per service are a procurement artefact, reviewed at adoption.
- **Data classification and flow mapping**: inventory what personal/regulated data exists, where it flows (including logs, traces, backups, analytics, support exports, model training), and which transfers need legal mechanisms (SCCs, adequacy, consent, derogations).
- **Encryption and key custody**: CMK in-region, external key stores (AWS XKS, GCP EKM, Azure Managed HSM / Dedicated HSM), confidential computing for data-in-use; customer-held keys mean provider access to ciphertext only — with availability trade-offs if the key service is unreachable.
- **Access sovereignty**: restrict operator/support access by geography and citizenship where required (provider sovereign cloud offerings: AWS European Sovereign Cloud, GCP sovereign controls / EU Data Boundary, Azure EU Data Boundary and sovereign clouds), customer lockbox approvals for support access, audit logs of provider access.
- **Partitioning by jurisdiction**: cell-based deployments per country/region with local data stores, global control plane minimised, cross-border replication only for permitted data classes; deletion and subject-rights workflows per jurisdiction.

AI-specific residency: model inference region pinning, prompt/log retention locations, training-data exclusion commitments, and vector-store residency — an LLM API call is a data transfer and must be mapped as one.

```
residency_check(service) = storage_region ∧ processing_region ∧ backup_region ∧ telemetry_region ∧ support_access
any global element = transfer to assess legally and technically
```

Evidence: data-flow diagrams, sub-processor lists, DPIAs, audit logs proving region pinning, and contractual commitments (DPA, residency addenda) aligned with technical controls — regulators test the alignment, not the marketing.

Procurement and architecture must move together: residency requirements written into RFPs and contracts before selection, sub-processor change notifications monitored, and exit plans that include data return/deletion certification. Engineering patterns that reduce residency risk by design — tokenisation of identifiers, de-identification pipelines for analytics, regional processing with only aggregates crossing borders — often cost less than sovereign infrastructure for every workload. Classify first, then spend sovereignty budget where the data and regulation actually demand it, and document the reasoning so future expansions inherit decisions instead of relitigating them.

## Worked example

Hypothetical: health platform expanding EU → India. EU data stays in EU regions with CMK, support access via lockbox, analytics on de-identified extracts only. India deployment: separate cell in India regions per DPDP and sector expectations, local backups, no cross-border replication of personal data, global control plane carries only aggregate operational metrics. AI features: inference pinned to in-jurisdiction model endpoints, prompts not retained for training, vector indexes resident with source data. Policy automation denies deployments outside approved regions per cell; quarterly residency audit scans resource inventory and data-flow logs for drift — including the classic leak: logs and traces shipped to a global observability account.

## Comparisons & trade-offs

| Dimension | AWS | GCP | Azure |
|---|---|---|---|
| Sovereign offerings | European Sovereign Cloud, GovCloud | Sovereign controls, EU Data Boundary | EU Data Boundary, sovereign clouds |
| External keys | XKS, CloudHSM | EKM, HSM | Managed/Dedicated HSM |
| Region enforcement | SCPs, Config | Org policies | Azure Policy locations |
| Support access control | Customer-controlled access patterns | Access transparency/approval | Customer Lockbox |
| Confidential compute | Nitro Enclaves | Confidential VMs/GKE | Confidential VMs/containers |

## Failure modes & traps

Logs/traces/backups quietly leaving the jurisdiction; AI API calls as unmapped transfers; support access bypassing residency assumptions; global services (DNS, identity, CDN) processing personal data unassessed; key custody theatre — CMK where provider still controls key use without customer approval; deletion workflows that miss replicas, indexes and backups.

## Interview follow-ups

**Q: Residency vs sovereignty in one minute?** A: Residency = data location; sovereignty = legal/operational control over access, addressed by key custody, access restrictions and sovereign cloud constructs.

**Q: How do you verify a service's residency?** A: Provider residency documentation per service, contract addenda, technical tests (resource inventory, flow logs), and re-verification when adopting new features.

**Q: Global SaaS with EU customers?** A: EU cell for personal data, minimised global metadata, transfer mechanisms documented, customer-facing transparency on sub-processors.

**Q: Encryption solves sovereignty?** A: Customer-held keys with approval-gated use substantially mitigate compelled-access risk; metadata, availability and legal process still need addressing.

**Q: Data subject deletion across cells?** A: Identity-to-cell routing, deletion propagation to replicas/indexes/backups with tombstones, evidence logs per request.

## Deep dive — derivations, edge cases and decision rules

### Residency as a conjunction, and the cost of a cell

Model each data flow as a chain of locations: storage, processing, backup, telemetry, support access and model inference. A flow is compliant only if every link sits inside the permitted set, so with per-link compliance probabilities $p_i$ (the chance a given link has been correctly configured and stays so), flow compliance is $\prod_i p_i$ — five links at $98\%$ each give $0.98^5 \approx 90.4\%$, which is why audits keep finding the one forgotten log export. The economic mechanism is cell fixed cost: each jurisdiction cell carries duplicated platform spend $F_c$ (landing zone, on-call, compliance evidence) plus variable cost, while a global deployment spreads $F_c$ once. Per-user compliance overhead is therefore $F_c / U_j$ for jurisdiction $j$ with $U_j$ users, and small jurisdictions are disproportionately expensive:

$$\text{overhead}_j = \frac{F_c}{U_j} + v, \qquad \text{cell justified if } U_j \cdot m > F_c + U_j \cdot v$$

where $m$ is per-user margin and $v$ variable cost per user. This inequality, not legal enthusiasm, decides whether a country gets a full cell, a shared regional cell, or tokenised processing with data kept elsewhere.

### Second example: a telemedicine firm entering three markets

Hypothetical: a telemedicine provider with $F_c = $ USD 55k per month per cell (platform share, security review, local support rota) evaluates Germany ($U = 180$k users), a smaller EU state ($U = 22$k) and India ($U = 400$k), with margin $m = $ USD 1.10 per user-month and $v = $ USD 0.35. Germany: $180\text{k} \times 1.10 = $ USD 198k against $55\text{k} + 63\text{k} = $ USD 118k, viable. India is comfortably viable at USD 440k against USD 195k. The small state yields USD 24.2k against USD 62.7k — a dedicated cell loses about USD 38k monthly, so it should ride the German EU cell if the regulation permits EU-level residency, which it typically does. Sensitivity: if a sovereign-cloud mandate raises $F_c$ to USD 110k, Germany's surplus shrinks to USD 25k and a price rise or shared-cell design becomes necessary; if margin halves to USD 0.55, even India needs $U > 110\text{k}/0.20$ style rechecking — precisely, break-even users are $F_c/(m-v) = 55\text{k}/0.20 = 275$k, so Germany at $180$k flips to unviable. Residency architecture is thus a market-entry filter, not merely an engineering preference.

### Leaks and edge cases

Crash dumps and support bundles routinely contain memory images with personal data and leave through ticketing systems nobody mapped. CDN and DNS providers process IP addresses, which are personal data in several regimes, in global anycast networks. Machine-learning feature stores replicate training extracts outside the cell during experimentation. Key custody with an external key store adds a hard dependency: if the customer's key service is unreachable, in-region data becomes unreadable, trading sovereignty for availability. Deletion requests must propagate to vector indexes, caches and backups, where tombstone-plus-expiry is usually the only feasible mechanism and must be documented as such. Employee access from a third country can constitute a transfer even when servers never move.

### Decision rules

- If $U_j < F_c/(m-v)$ for a jurisdiction, then use a shared regional cell or tokenisation; do not build a dedicated cell.
- If any flow link (telemetry, support, inference) cannot be pinned, then classify that flow as a transfer and obtain a legal mechanism before launch.
- If external key custody is adopted, then require key-service availability of at least the workload SLO plus a tested break-glass procedure.
- If a new managed service lacks a residency commitment for storage and processing, then keep regulated data classes off it regardless of feature appeal.
- If audit finds one unpinned export, then re-audit all five links; the conjunction model says siblings are likely.

### Sources

- [Google Cloud Assured Workloads data boundaries](https://docs.cloud.google.com/assured-workloads/docs/data-boundaries)
- [AWS KMS external key stores documentation](https://docs.aws.amazon.com/kms/latest/developerguide/keystore-external.html)

## Cheat sheet

- Pin regions by policy; verify storage, processing, backup, telemetry, support paths.
- Map data flows including logs and AI calls; classify before architecting.
- Key custody (XKS/EKM/HSM) and lockbox access for sovereignty.
- Cell per jurisdiction for regulated data; global plane carries minimal metadata.
- Evidence: inventory scans, flow logs, DPIA, contracts aligned with controls.

## Primary sources


- AWS Documentation, Well-Architected Framework pillars (six pillars): https://docs.aws.amazon.com/wellarchitected/latest/framework/workloads.html
- AWS Documentation, What Is AWS Control Tower? (landing zone, controls, Account Factory): https://docs.aws.amazon.com/controltower/latest/userguide/what-is-control-tower.html
- Google Cloud Documentation, Landing zone design in Google Cloud: https://cloud.google.com/architecture/landing-zones

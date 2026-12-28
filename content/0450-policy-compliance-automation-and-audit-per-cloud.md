---
title: Policy, compliance automation and audit per cloud
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 450
---
# Policy, compliance automation and audit per cloud

> 18.4 IaC, CI/CD & release engineering · Priority P1

## Definition

Policy, compliance automation and audit per cloud encode rules — allowed regions, encryption, public exposure, logging, tagging — as machine-enforced guardrails with continuous evidence collection: AWS Organizations SCPs + Config + Security Hub, GCP Organization Policies + Security Command Center, Azure Policy + Defender for Cloud / Purview. Audit is the immutable record of who did what, retained and queryable.

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           |   Policy, compliance automation and    |
           |            audit per cloud             |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

Compliance by annual screenshot fails at cloud speed. The model that works: preventive controls block the irreversible mistakes, detective controls find and ticket the rest within hours, and evidence is a by-product of the platform rather than a quarterly archaeology project.

## How it works

Three control types, deliberately balanced:
- **Preventive**: SCPs/organization policies/Azure Policy deny effects — cannot disable audit logging, cannot deploy outside approved regions, cannot make storage public, cannot use unencrypted volumes. Few, high-confidence, tested in sandbox first; every preventive control needs an exemption path with owner and expiry.
- **Detective**: AWS Config rules, GCP SCC findings / Forseti-style scanners, Azure Policy audit effects evaluating continuously; findings routed to owners with SLAs by severity, auto-remediation for safe fixes (enable logging, apply tags, close public ports) with change records.
- **Evidence/audit**: CloudTrail (org trail to log-archive account, log-file validation, Object Lock), Cloud Audit Logs (admin activity, data access where enabled, aggregated sinks), Azure Activity Log + Entra logs to Log Analytics/SIEM. Retention per regulation (often 1–7 years), immutable storage, access restricted to security/audit roles, alerting on high-risk events (policy changes, root/owner use, logging tampering).

Frameworks mapping: controls mapped to CIS Benchmarks, NIST, SOC 2, ISO 27001, PCI DSS via Security Hub standards, SCC compliance reports, Defender regulatory compliance dashboard — one control implementation satisfying many framework line items, with shared-responsibility boundaries documented per service.

Policy as code: policies in Git, reviewed, tested against sandbox accounts, rolled out in audit mode before deny mode, with compliance dashboards showing coverage (% accounts/projects/subscriptions under each control) — uncovered scope is the finding auditors actually care about.

```
control_coverage = resources_evaluated / resources_in_scope    (target 100%; gaps named, not averaged away)
remediation_sla: critical 24h, high 7d, medium 30d (example) with ageing reports to owners
```

Data protection controls complete the picture: DLP scanning (Macie, Sensitive Data Protection, Purview), key-management requirements, backup policies enforced centrally (AWS Backup policies, backup plans, Azure Backup policies), and vulnerability management feeding the same findings queue.

Continuous compliance also covers change management: infrastructure changes through reviewed pipelines, emergency changes logged and retrospectively approved, and segregation of duties enforced by identity design rather than policy documents. Vulnerability and patch posture feed the same system — scanner findings with SLAs, golden images rebuilt on cadence, exception ageing reviewed monthly. The cultural marker of maturity is engineers checking compliance dashboards before auditors ask, because controls were designed with delivery teams instead of imposed on them; security that blocks releases without explanation gets routed around, and routed-around controls provide neither security nor evidence.

## Worked example

Hypothetical SOC 2 + PCI estate across 80 AWS accounts. Preventive: SCPs deny CloudTrail tampering, public S3, unapproved regions, non-PCI accounts touching cardholder VPCs. Detective: Config rules for encryption, MFA, open security groups; Security Hub aggregates GuardDuty/Inspector/Macie findings into one queue with owner routing by account tags. Evidence: org CloudTrail to immutable log account, Config snapshots, access reviews quarterly. Auditor request "prove encryption and logging across production" becomes a dashboard export with coverage percentages and exception list — two exceptions, both expiring, both owned. The programme metric is mean time to remediate critical findings, trending down quarter over quarter.

## Comparisons & trade-offs

| Dimension | AWS | GCP | Azure |
|---|---|---|---|
| Preventive ceiling | SCPs, permission boundaries | Org policies, VPC-SC | Azure Policy deny, RBAC |
| Detective engine | Config rules, Security Hub | SCC, policy analyser | Azure Policy audit, Defender |
| Audit log | CloudTrail org trail | Cloud Audit Logs | Activity + Entra logs |
| Framework mapping | Security Hub standards | SCC compliance | Defender regulatory compliance |
| Auto-remediation | SSM Automation, EventBridge | SCC/Eventarc functions | Policy deployIfNotExists, Logic Apps |

## Failure modes & traps

Preventive policies so broad they block incident response; exemptions without expiry becoming permanent architecture; audit logs in accounts workload admins can modify; findings queues nobody owns; compliance dashboards averaging away uncovered accounts; data-access logging disabled for cost then needed for forensics; controls mapped to frameworks on paper with no technical enforcement.

## Interview follow-ups

**Q: Preventive vs detective balance?** A: Prevent the irreversible and security-critical (logging off, public data, region escape); detect and remediate the rest to keep delivery moving.

**Q: Exemption process?** A: Ticket with business justification, compensating controls, owner, expiry ≤90 days, visible on compliance dashboard; expired exemptions auto-revert to enforcement.

**Q: Prove audit log integrity?** A: Immutable storage (Object Lock/retention), log validation digests, separate security account, alerting on gaps in delivery.

**Q: Multi-cloud policy consistency?** A: Common control intent, native implementation per cloud, unified findings view; do not force identical mechanisms.

**Q: Auditor-ready evidence?** A: Continuous collection mapped to framework controls, coverage metrics, exception register, access-review records — generated, not assembled.

## Deep dive — derivations, edge cases and decision rules

### Findings queues and the arithmetic of remediation

Detective controls (AWS Config/Security Hub, GCP Security Command Center, Azure Policy/Defender) generate findings at some rate $\lambda$; teams remediate at rate $\mu$. The backlog follows the same drain equation as any queue,

$$\frac{dB}{dt} = \lambda - \mu, \qquad \text{coverage} = \frac{\text{resources evaluated}}{\text{resources in scope}}$$

so a programme generating $900$ findings/month against remediation capacity of $700$/month grows its backlog by $200$ monthly regardless of dashboard quality, and mean age of findings rises until auditors or attackers find the oldest ones. Auto-remediation changes $\mu$ structurally for safe classes (enable logging, encrypt volume, remove public access), but each automated fix is itself a production change needing guardrails and rollback. Coverage is the second hidden variable: a control passing on $98\%$ of evaluated resources means little if only $60\%$ of accounts are enrolled, because effective protection is the product, about $59\%$. Preventive controls (SCPs, organisation policies, Azure Policy deny) reduce $\lambda$ at the source for the classes they cover, which is why shifting a finding class from detective to preventive is worth more than faster ticketing.

### Second example: healthcare estate across two clouds

Consider a hypothetical healthcare provider running $45$ AWS accounts and $60$ Azure subscriptions under HIPAA and SOC 2. Baseline scanning produces $2{,}600$ open findings; analysis shows $55\%$ belong to five repeatable classes (unencrypted snapshots, missing tags, public storage, overly broad security groups, disabled logging). Auto-remediating the three safe classes and adding preventive policies for public storage and logging cuts new-finding inflow from $900$ to about $380$/month, while a two-engineer remediation rota closes $500$/month, so the backlog now drains at $120$/month and clears in roughly $22$ months — still too slow. Sensitivity: a one-time remediation sprint closing $1{,}200$ low-risk findings by bulk fix cuts the horizon to about $12$ months, whereas enrolling the remaining $15\%$ of subscriptions first raises findings by an estimated $400$ (previously invisible resources) while genuinely improving coverage from $85\%$ to $100\%$; the honest sequence is enrol, accept the spike, then drain. Audit-log retention sizing is its own calculation: $45$ accounts generating $2$ GB/day of CloudTrail and Azure activity data each is $90$ GB/day, so seven-year immutable retention is about $230$ TB before compression, roughly $40$ TB compressed — cheap in archive storage, expensive if kept in hot SIEM indexes, which argues for tiered retention with rehydration procedures tested before an incident.

### Where compliance automation misleads

Compliance scores average away the one internet-exposed database among ten thousand compliant resources. Exemptions renewed by habit become permanent architecture with paperwork. Auto-remediation loops fight legitimate configurations, flapping resources and training owners to disable the control. Evidence collected from the same accounts workload admins control can be tampered with, undermining the audit it supports. Framework mappings claim coverage for controls that are only partially implemented technically, a gap auditors increasingly probe with their own tooling.

### Decision rules

- If finding inflow exceeds remediation capacity for two consecutive months, then convert the top finding class to preventive control or auto-remediation; exhortation will not close a queueing gap.
- If control coverage is under $95\%$ of accounts or subscriptions, then report coverage before pass rate and enrol the remainder before celebrating scores.
- If an exemption has been renewed twice, then require architecture review and a funded remediation date instead of a third renewal.
- If audit logs are retained hot beyond $90$ days purely for forensics, then tier them to immutable archive with a tested rehydration runbook.

Control testing should include negative tests: deliberately attempt the prohibited action in a sandbox account — disable logging, create public storage, deploy to a banned region — and verify the preventive control blocks it and the attempt itself is logged and alerted. Policies that have never been observed blocking anything may be mis-scoped in ways dashboards cannot show, because a control evaluating zero resources reports perfect compliance. Quarterly negative testing converts assumed guardrails into demonstrated ones, which is exactly the evidence auditors and incident reviewers ask for after something goes wrong.

### Sources

- [AWS Security Hub enabling a security standard](https://docs.aws.amazon.com/securityhub/latest/userguide/enable-standards.html)
- [Microsoft Defender for Cloud regulatory compliance](https://learn.microsoft.com/hr-hr/azure/defender-for-cloud/concept-regulatory-compliance-standards)

## Cheat sheet

- Prevent irreversible, detect the rest, evidence as by-product.
- SCPs/Org Policies/Azure Policy; Config/SCC/Defender findings with owner SLAs.
- Org audit trail to immutable log account; alert on tampering and root use.
- Exemptions owned, expiring, visible. Coverage % reported honestly.
- Policy as code: audit mode first, then deny.

## Primary sources


- AWS Documentation, What Is AWS Control Tower? (landing zone, controls, Account Factory): https://docs.aws.amazon.com/controltower/latest/userguide/what-is-control-tower.html
- Google Cloud Documentation, Landing zone design in Google Cloud: https://cloud.google.com/architecture/landing-zones
- Microsoft Learn, Comparing AKS with other Azure container options (AKS Automatic, Container Apps, Functions): https://learn.microsoft.com/en-us/azure/aks/compare-container-options-with-aks

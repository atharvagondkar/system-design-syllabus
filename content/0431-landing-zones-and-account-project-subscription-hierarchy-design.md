---
title: Landing zones and account/project/subscription hierarchy design
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 431
---
# Landing zones and account/project/subscription hierarchy design

> 18.2 Landing zones, identity & networking · Priority P0

## Definition

A landing zone is the pre-built foundation of accounts/projects/subscriptions, identity, networking, policy and logging into which workloads are deployed safely by default. Hierarchy design decides blast radius, billing, policy inheritance and quota boundaries before the first workload arrives.

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           |           Landing zones and            |
           | account/project/subscription hierarchy |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

Think of it as city planning: zones for production, non-production, shared services, security tooling and sandbox experimentation, each with its own walls. Retrofitting hierarchy after hundreds of workloads exist is the most expensive migration nobody budgets for.

## How it works

The hierarchy per cloud:

- **AWS**: Organizations with Organizational Units (OUs) — typically Security, Infrastructure, Workloads (Prod/Non-Prod), Sandbox, Suspended. Accounts are the isolation unit: one account per workload/environment is the norm. Service Control Policies (SCPs) cap permissions per OU/account; Control Tower automates account vending with guardrails; IAM Identity Center for human access; centralised CloudTrail/Config aggregation into a log-archive account.
- **GCP**: Organization → Folders (by environment/business unit) → Projects. Projects are the billing/quota/IAM boundary; Organization Policies constrain services, regions and sharing; Shared VPC lets a host project own networking while service projects run workloads. VPC Service Controls add data-exfiltration perimeters around sensitive projects.
- **Azure**: Management Groups → Subscriptions → Resource Groups. Azure Policy and RBAC inherit down management groups; subscriptions are billing/quota boundaries; resource groups are lifecycle containers. Landing-zone accelerators (CAF/ALZ) deploy hub networking, policy and logging as code. Policy initiatives enforce diagnostics, allowed regions, and deny public exposure.

Cross-cutting design decisions:
- **Account vending**: self-service request → automated provisioning with baseline (logging, backup, policy, network attachment, tags) in minutes; manual tickets create shadow estates.
- **Network hub**: central transit (Transit Gateway / Network Connectivity Center / Virtual WAN) with inspection, DNS and egress control; spokes per workload account.
- **Policy as code**: guardrails in version control, tested in a sandbox OU/folder/management group, rolled out with exemptions that expire.
- **Tagging/labels**: cost centre, owner, environment, data classification — enforced at creation, reported weekly; untagged spend is unowned spend.

```
blast_radius(account) = workloads_in_account × shared_credentials × shared_network_paths
design goal: one workload compromise or quota exhaustion cannot cascade
```

Identity sits above the hierarchy: one workforce identity provider federated into all clouds, permission sets/roles defined centrally, break-glass accounts with hardware MFA and alerting on every use. Human access is short-lived and just-in-time for production, with approvals recorded; long-lived access keys for people are denied by policy. Workload identity is separate and scoped per service. The landing zone also owns the boring defaults that decide audit outcomes: encryption with managed keys, backup policies, diagnostic settings shipped to the log account, and public-access blocks applied at the highest level the cloud allows, so a new account is compliant before its first workload deploys.

## Worked example

Hypothetical scale-up: 60 engineers, 25 services, PCI scope for payments. Design: AWS Organizations with Security OU (log archive, audit), Infrastructure OU (network hub, shared CI), Workloads-Prod OU with one account per service tier (payments isolated for PCI), Workloads-NonProd, Sandbox with budget caps and auto-nuke after 30 days. SCPs deny leaving the org, disabling CloudTrail, and using unapproved regions. New service = vended account in 15 minutes with VPC spoke, logging and backup baseline. The payments account's isolation shrinks PCI audit scope to one account instead of the estate — the hierarchy pays for itself at audit time.

## Comparisons & trade-offs

| Dimension | AWS | GCP | Azure |
|---|---|---|---|
| Hierarchy | Org → OU → Account | Org → Folder → Project | MG → Subscription → RG |
| Guardrail mechanism | SCPs + Control Tower | Org Policies + VPC-SC | Azure Policy + RBAC inheritance |
| Network sharing | Transit Gateway, RAM sharing | Shared VPC | Hub VNet / Virtual WAN |
| Vending automation | Control Tower / AFT | Project factory (Terraform) | ALZ + subscription vending |
| Identity centre | IAM Identity Center | Cloud Identity / Workspace | Entra ID |

## Failure modes & traps

One giant production account (quota, blast radius, audit scope all maximal); sandbox accounts with production data or no expiry; policy exemptions without owners or end dates; hub network as single point of failure or throughput bottleneck; hierarchy mirroring the org chart so re-orgs force migrations; logging that workloads can disable; vending so slow that teams route around it.

## Interview follow-ups

**Q: Account per service or per team?** A: Per workload/environment where isolation, quota or compliance demands; per team for small related services — balance vending overhead against blast radius.

**Q: How do guardrails avoid blocking delivery?** A: Preventive policies only for irreversible/security-critical actions; detective rules with SLAs for the rest; exemptions with expiry and owner.

**Q: Multi-cloud landing zones?** A: Same zone concepts, native mechanisms per cloud, common policy intent expressed per cloud; do not force one cloud's hierarchy onto another.

**Q: M&A estate integration?** A: Separate OU/folder/MG with restricted trust, inventory first, migrate into standard vending over time.

**Q: Measure landing-zone health?** A: Vending lead time, % workloads on baseline, policy exemption count/age, untagged spend, audit findings per account.

## Cheat sheet

- Accounts/projects/subscriptions are the blast-radius and billing unit — one per workload/environment.
- OUs/folders/management groups carry inherited guardrails (SCP / Org Policy / Azure Policy).
- Vending automation + hub networking + central logging = landing zone minimum.
- Sandbox with budgets and expiry; security/log accounts isolated and immutable.
- Hierarchy by environment and risk, not by org chart.

## Primary sources


- AWS Documentation, What Is AWS Control Tower? (landing zone, controls, Account Factory): https://docs.aws.amazon.com/controltower/latest/userguide/what-is-control-tower.html
- Google Cloud Documentation, Landing zone design in Google Cloud: https://cloud.google.com/architecture/landing-zones
- Microsoft Learn, Comparing AKS with other Azure container options (AKS Automatic, Container Apps, Functions): https://learn.microsoft.com/en-us/azure/aks/compare-container-options-with-aks

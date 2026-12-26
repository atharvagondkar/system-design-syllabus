---
title: IAM compared: AWS IAM vs GCP IAM vs Microsoft Entra ID + RBAC
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 432
---
# IAM compared: AWS IAM vs GCP IAM vs Microsoft Entra ID + RBAC

> 18.2 Landing zones, identity & networking · Priority P0

## Definition

Cloud IAM decides who (human, workload, service) can do what on which resources under what conditions. AWS IAM, GCP IAM and Microsoft Entra ID + Azure RBAC implement the same idea with different policy models: AWS evaluates identity- and resource-based policies with explicit deny; GCP IAM is allow-based with deny policies and organization constraints layered on; Azure splits authentication/directory (Entra ID) from resource authorization (Azure RBAC role assignments at management-group/subscription/resource-group/resource scope).

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           | AWS IAM vs GCP IAM vs Microsoft Entra  |
           |               ID + RBAC                |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

Authorization is a graph problem disguised as JSON. The failures are rarely syntax; they are over-broad grants accumulating, confused-deputy paths through services, and long-lived credentials nobody remembers issuing. Design for least privilege that is measurable: unused-permission reports, short-lived tokens, and policy tests in CI.

## How it works

Core building blocks per cloud:
- **AWS**: principals assume roles via STS (short-lived credentials); policies attach to identities or resources; permission boundaries cap a role's maximum; SCPs cap whole accounts; condition keys (source VPC, tags, MFA, principal org) refine grants. IAM Access Analyzer finds external/public access and unused permissions; policy simulation and `AccessDenied` debugging via CloudTrail.
- **GCP**: roles (predefined/custom) bound to members at org/folder/project/resource level; service accounts are both identities and resources (impersonation chains are a classic privilege-escalation path); Workload Identity Federation exchanges external OIDC tokens without keys; IAM Recommender flags unused permissions; deny policies and VPC Service Controls add guardrails.
- **Azure**: Entra ID holds users/groups/service principals/managed identities, Conditional Access enforces MFA/device/location; Azure RBAC assigns roles (Owner/Contributor/Reader plus data-plane roles) at scopes with inheritance; Privileged Identity Management (PIM) makes elevation just-in-time with approval; managed identities remove stored secrets for workloads.

Workload identity is the modern default everywhere: IRSA/Pod Identity (EKS), Workload Identity (GKE), Entra Workload ID (AKS), plus instance/task roles. Human access: federated SSO, permission sets, no long-lived access keys, break-glass accounts alarmed.

```
effective_permission = (identity_policies ∪ resource_policies) − explicit_denies, capped by boundaries/SCPs/org constraints
least_privilege_metric = permissions_used_90d / permissions_granted   (target: shrink denominator continuously)
```

Policy as code: roles defined in Terraform/Bicep, reviewed like code, tested with policy simulators and linting (e.g. checkov/OPA) to block `*:*`, public principals and privilege-escalation actions (`iam:PassRole` + compute creation, `serviceAccountTokenCreator`, `Microsoft.Authorization/roleAssignments/write`).

Federation standards tie it together: SAML/OIDC from the corporate IdP for humans, OIDC token exchange for CI systems (GitHub Actions to cloud roles without stored keys), and SPIFFE-style workload identity inside Kubernetes. Session duration is a security dial — minutes for production elevation, hours for read-only — balanced against re-authentication friction that drives workarounds. Access reviews close the loop quarterly: managers certify group membership, owners certify service accounts, and anything unclaimed is disabled, not debated.

## Worked example

Hypothetical incident review: a CI role held `s3:*` on all buckets "temporarily" for 14 months; a compromised build could read customer exports. Fix path: Access Analyzer shows the role used 6 actions on 2 buckets in 90 days; replace with scoped policy + resource condition on bucket tags; add SCP denying S3 access outside the org; alert on policy changes via CloudTrail. Same exercise on GCP: IAM Recommender proposes a custom role from observed usage; on Azure: PIM removes standing Owner, replaced by eligible assignment with 4-hour activation. The pattern is identical: measure usage, shrink grant, make elevation temporary and logged.

## Comparisons & trade-offs

| Dimension | AWS IAM | GCP IAM | Entra ID + Azure RBAC |
|---|---|---|---|
| Policy model | Identity + resource policies, explicit deny | Allow bindings + deny policies | RBAC assignments, inheritance by scope |
| Guardrail ceiling | SCPs, permission boundaries | Org policies, VPC-SC | Azure Policy, management groups |
| Workload identity | Roles, IRSA/Pod Identity | Service accounts, WIF | Managed identities |
| JIT elevation | Identity Center permission sets | Privileged Access Manager | PIM |
| Unused-permission tooling | Access Analyzer | IAM Recommender | Entra ID access reviews |

## Failure modes & traps

Wildcard actions/resources in production; service-account key files committed to repos; impersonation chains (`actAs`/`TokenCreator`) granting silent escalation; resource policies granting public or cross-account access unnoticed; confusing Azure control-plane roles (Contributor) with data-plane access; standing Owner/Administrator for humans; permissions granted to groups nobody audits; break-glass accounts without MFA or alerting.

## Interview follow-ups

**Q: Debug an AccessDenied in production.** A: Identify principal, action, resource, conditions; check identity + resource policies, boundaries, SCPs/org policies; use policy simulator / IAM troubleshooter / Azure RBAC evaluation and audit logs rather than widening grants blindly.

**Q: Cross-account access pattern?** A: Role assumption with external ID / trust conditions, scoped session policies, short duration; never shared access keys.

**Q: How do you roll out least privilege without breaking prod?** A: Observe usage 30–90 days, generate scoped policies, deploy in report/dry-run where supported, canary by account/project, keep rollback ready.

**Q: Secrets for workloads?** A: Managed/workload identity first; secret managers with rotation for third-party credentials; no static cloud keys.

**Q: Audit readiness?** A: Centralised audit logs (CloudTrail, Cloud Audit Logs, Azure Activity/Entra logs) in an isolated account, access reviews quarterly, policy changes alerted.

## Cheat sheet

- AWS: explicit deny wins; SCPs/boundaries cap; roles over users.
- GCP: allow bindings; watch service-account impersonation; WIF kills keys.
- Azure: Entra ID = who, RBAC = what at scope; PIM for JIT elevation.
- Measure used vs granted permissions; shrink continuously.
- Policy as code + escalation-action linting in CI.

## Primary sources


- AWS Documentation, What Is AWS Control Tower? (landing zone, controls, Account Factory): https://docs.aws.amazon.com/controltower/latest/userguide/what-is-control-tower.html
- Google Cloud Documentation, Landing zone design in Google Cloud: https://cloud.google.com/architecture/landing-zones
- Microsoft Learn, Comparing AKS with other Azure container options (AKS Automatic, Container Apps, Functions): https://learn.microsoft.com/en-us/azure/aks/compare-container-options-with-aks

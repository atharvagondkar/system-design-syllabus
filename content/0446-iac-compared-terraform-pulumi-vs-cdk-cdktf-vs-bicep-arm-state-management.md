---
title: IaC compared: Terraform/Pulumi vs CDK/CDKTF vs Bicep/ARM, state management
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 446
---
# IaC compared: Terraform/Pulumi vs CDK/CDKTF vs Bicep/ARM, state management

> 18.4 IaC, CI/CD & release engineering · Priority P0

## Definition

Infrastructure as Code declares cloud resources in versioned files applied by an engine that diffs desired vs actual state: Terraform/OpenTofu and Pulumi (multi-cloud), AWS CDK (generates CloudFormation), CDKTF (deprecated and archived 2025-12-10; do not adopt for new work), and Azure Bicep/ARM, plus GCP's Terraform provider and Config Connector. State management — where the record of what exists lives, who can lock it, how drift is detected — is the operational core.

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           |    Terraform/Pulumi vs CDK/CDKTF vs    |
           |      Bicep/ARM, state management       |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

IaC turns infrastructure into software: reviewed, tested, repeatable across environments. The engine choice matters less than module design, state hygiene and policy guardrails. Most IaC pain is state pain: corrupted, locked, drifted or shared state files.

## How it works

- **Terraform/OpenTofu**: HCL, provider ecosystem for every cloud, plan/apply workflow, state backends (S3+DynamoDB lock, GCS, Azure Blob) with locking and versioning. Modules encapsulate patterns; workspaces or separate state per environment (separate state preferred for blast radius). Drift detection via scheduled plan; import blocks for adopting existing resources.
- **Pulumi**: general-purpose languages (TypeScript, Python, Go), same provider model, state in Pulumi Cloud or self-managed backends; appeals to developers, risks overly clever code where declarative HCL would be clearer.
- **CDK / CDKTF**: CDK synthesises CloudFormation — AWS-native, constructs library (L2/L3 patterns), stack/StackSets deployment; CDKTF generated Terraform config from code but was deprecated/archived on 2025-12-10 with no further fixes; treat existing CDKTF as legacy to migrate to Terraform/HCL or Pulumi. CloudFormation itself: change sets, drift detection, StackSets for multi-account rollout.
- **Bicep/ARM**: Bicep compiles to ARM templates, Azure-native, what-if deployments, deployment stacks for lifecycle management; no state file — Azure Resource Manager is the state, which removes state-locking problems and adds template-scope quirks.

State discipline: remote state with locking, encryption and versioning; one state per environment/component (network, data, app tiers split so a bad apply cannot take everything); never hand-edit state except via `state mv/rm` with review; secrets in state are plaintext-equivalent — encrypt backend, restrict access, mark sensitive outputs.

```
blast_radius(apply) ∝ resources_in_state × privilege_of_apply_role
pipeline: fmt/lint → validate → policy check (OPA/Sentinel/checkov) → plan artifact → approval → apply with saved plan
```

Policy as code gates plans: no public buckets, encryption required, allowed regions/instance types, tagging mandatory. Testing: unit tests for modules (terraform test, Terratest), plan assertions in CI, ephemeral environments for module changes.

Module design is API design: inputs with validation, outputs consumers actually need, sensible defaults encoding organisational policy (encryption, logging, tags), and examples that run in CI. Golden modules for VPC, cluster, database and service patterns let application teams self-serve without re-litigating security settings, while escape hatches are explicit variables rather than forks. Versioning follows semantic rules — breaking changes bump major versions with migration notes — and consumers pin versions, upgrading deliberately instead of absorbing surprise changes on every plan. The platform team's product is these modules plus the pipeline around them; measure adoption and time-to-first-deploy, not lines of HCL.

## Worked example

Hypothetical platform: landing zone + 40 services across dev/stage/prod on AWS with some GCP analytics. Structure: modules repo (vpc, eks, rds, service) versioned semantically; live repo with per-environment directories and separate state per component; Atlantis/GitHub Actions runs plan on PR, apply on merge with saved plan artifact and environment protection rules. Policy checks block public S3, unencrypted volumes, missing tags. Drift job nightly: plan with `-detailed-exitcode`, alert on unexpected diffs, auto-remediate only tagged-safe resources. Incident lesson encoded: a shared single state for all prod once locked during an apply and blocked an emergency change — hence state splitting by component.

## Comparisons & trade-offs

| Dimension | Terraform/OpenTofu | Pulumi | CDK/CloudFormation | Bicep/ARM |
|---|---|---|---|---|
| Language | HCL | TS/Python/Go/etc. | TS/Python/etc. → CFN | Bicep DSL → ARM |
| Clouds | All | All | AWS | Azure |
| State | File you manage (remote backend) | Backend (cloud/self) | Service-managed stacks | Service-managed (ARM) |
| Ecosystem | Largest provider/module registry | Growing, code reuse | AWS constructs | Azure modules (AVM) |
| Risk | State management burden | Over-abstraction | AWS lock-in, CFN limits | Azure lock-in |

## Failure modes & traps

Local state files committed to git; one mega-state for the whole estate; apply from laptops with admin credentials; modules without version pinning so every plan changes everything; secrets readable in state by broad audiences; manual console changes creating drift nobody reconciles; `count`-based resources renumbering and destroying on list changes (use `for_each` with stable keys).

## Interview follow-ups

**Q: Terraform vs native (CDK/Bicep)?** A: Multi-cloud or existing skills favour Terraform; single-cloud teams may prefer native constructs and service-managed state — decide per estate, standardise, avoid both for the same resources.

**Q: State locking contention?** A: Split state by component/environment, short applies, queue applies in CI, break-glass unlock procedure with audit.

**Q: Importing existing infrastructure?** A: Inventory, import blocks/resources incrementally, plan until clean, then enforce policy; never big-bang rewrite of production state.

**Q: Secrets in IaC?** A: Reference secret managers, never plaintext variables in git; state backend encrypted and access-logged; rotate anything that touched state broadly.

**Q: Drift response?** A: Detect nightly, classify (emergency fix vs unauthorised), codify or revert within SLA, alert on security-relevant drift immediately.

## Deep dive — derivations, edge cases and decision rules

### Plan time, graph width, and lock contention

IaC engines walk a dependency graph; apply time is bounded below by the critical path, not total resource count. With parallelism $P$ (Terraform's default graph walk is commonly tuned around $10$ concurrent operations) and per-resource API latency $t_i$,

$$T_{apply} \ge \max\left(\text{critical path},\; \frac{\sum_i t_i}{P}\right), \qquad \Pr[\text{lock wait}] \approx \frac{\text{applies/day} \times T_{apply}}{86{,}400}$$

The second relation explains state-splitting quantitatively: one shared state applied $30$ times/day with $12$-minute applies is locked $360$ minutes/day, so a random emergency change has roughly a $25\%$ chance of queueing behind someone else's apply. Splitting into $10$ component states cuts each lock's busy fraction roughly tenfold and shrinks blast radius, at the cost of cross-state references that must be versioned like APIs. Bicep/ARM and CloudFormation avoid file-state locking because the cloud service holds state, but they substitute deployment-scope and stack-operation serialisation; the contention moves, it does not vanish. Pulumi and CDK add a compile/synthesis step whose nondeterminism (timestamps, map iteration order) can produce phantom diffs that erode trust in plans.

### Second example: multi-account network rollout

Imagine a hypothetical platform team rolling a firewall-rule change to $140$ AWS accounts plus $30$ Azure subscriptions. As one Terraform state, the plan touches $1{,}900$ resources, takes $25$ minutes, and a single failed account blocks the rest; applied as per-account states from a pipeline matrix, each apply touches about $14$ resources and finishes in $90$ seconds, so $170$ applies at parallelism $20$ complete in roughly $13$ minutes with failures isolated per account. Sensitivity: if the change instead touches a shared transit-gateway state that every account depends on, that one state becomes the critical path and its $18$-minute apply gates the whole rollout no matter how the rest is sharded — dependency topology, not state count, sets the floor. Drift compounds the picture: if console edits touch $2\%$ of resources monthly, a $1{,}900$-resource state shows about $38$ drifted resources per plan, burying the intended change in noise, whereas per-account states surface drift where the owning team can act on it.

### Failure modes in state itself

State files contain sensitive values in plaintext-equivalent form, so backend access is effectively secret access. A force-unlock during a genuinely running apply can interleave two writers and corrupt state lineage. Renaming a module without moved blocks plans a destroy-and-recreate of production resources that looks innocuous in a long plan. Provider upgrades can change default arguments, producing diffs across hundreds of resources that nobody intended. Importing resources without matching configuration generates perpetual diffs that train teams to ignore plan output — the most dangerous cultural failure in IaC.

### Decision rules

- If a state's lock is busy more than $10\%$ of the working day, then split it by component or environment before adding more resources.
- If a plan routinely exceeds $200$ resource changes, then shard the state or stage the rollout; reviewers cannot meaningfully approve larger diffs.
- If drift exceeds $1\%$ of resources monthly, then enforce preventive policy and nightly drift alerts before expanding IaC coverage.
- If a module change renames resources, then require moved/import blocks and a plan showing zero destroys as a merge gate.

Module supply-chain hygiene mirrors application dependencies. Pin module and provider versions, review changelogs for major bumps, and mirror critical modules internally if registry availability is a concern. A provider release that changes a default — public access, encryption, logging — can alter hundreds of resources on the next plan, so provider upgrades deserve their own pull request with plan review, separate from feature changes. Treat the plan output of a provider bump as a security review, because in effect it is one: defaults are policy, whether or not anyone voted on them.

### Sources

- [HashiCorp Terraform state documentation](https://developer.hashicorp.com/terraform/language/state)
- [Azure Bicep overview](https://learn.microsoft.com/en-us/azure/azure-resource-manager/bicep/overview)

## Cheat sheet

- Terraform/OpenTofu multi-cloud; Pulumi code-first; CDK→CloudFormation; Bicep→ARM.
- Remote locked encrypted state, split by environment/component.
- Plan artifacts + policy checks + approval before apply; no laptop applies.
- Modules versioned and pinned; `for_each` stable keys over `count`.
- Drift detection scheduled; state contains secrets — guard it accordingly.

## Primary sources


- AWS Documentation, What Is AWS Control Tower? (landing zone, controls, Account Factory): https://docs.aws.amazon.com/controltower/latest/userguide/what-is-control-tower.html
- Google Cloud Documentation, Landing zone design in Google Cloud: https://cloud.google.com/architecture/landing-zones
- Microsoft Learn, Comparing AKS with other Azure container options (AKS Automatic, Container Apps, Functions): https://learn.microsoft.com/en-us/azure/aks/compare-container-options-with-aks
- HashiCorp Developer, CDK for Terraform (deprecated 2025-12-10): https://developer.hashicorp.com/terraform/cdktf

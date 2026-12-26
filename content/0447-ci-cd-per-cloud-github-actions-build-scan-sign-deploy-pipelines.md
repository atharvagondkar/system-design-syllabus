---
title: CI/CD per cloud + GitHub Actions: build, scan, sign, deploy pipelines
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 447
---
# CI/CD per cloud + GitHub Actions: build, scan, sign, deploy pipelines

> 18.4 IaC, CI/CD & release engineering · Priority P1

## Definition

CI/CD pipelines build, test, scan, sign and deploy software: GitHub Actions as the common control plane, plus native services (CodePipeline/CodeBuild, Cloud Build, Azure Pipelines) and deploy engines (Argo CD, CodeDeploy, Cloud Deploy, Azure DevOps environments). The pipeline is where supply-chain security and release safety are enforced mechanically.

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           |  build, scan, sign, deploy pipelines   |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

A pipeline is a factory with quality gates: every commit produces an immutable artifact with provenance; promotion moves that artifact through environments with increasing scrutiny. If a human can deploy something the pipeline did not build and sign, the gates are decoration.

## How it works

Reference pipeline stages:
1. **Build**: hermetic-ish builds with pinned dependencies, dependency caching, SBOM generation; produce container image or package once.
2. **Test**: unit, integration, contract tests; coverage and flaky-test quarantine with ownership.
3. **Scan**: SAST, dependency CVE scan, secret scanning, IaC scanning (checkov/tfsec), container image scan; policy gates with expiring waivers.
4. **Sign/attest**: cosign keyless signing, SLSA provenance, push to registry by digest.
5. **Deploy**: GitOps or pipeline-driven rollout to staging, smoke tests, progressive delivery to production with automated rollback on SLO burn.

Identity: CI assumes cloud roles via OIDC federation (GitHub Actions → AWS IAM role / GCP Workload Identity Federation / Azure federated credentials) — no stored cloud keys. Permissions scoped per repo/environment; production deploy roles separate from build roles; environment protection rules require approvals for prod.

Per-cloud natives: AWS CodePipeline/CodeBuild/CodeDeploy (blue/green for ECS/EC2/Lambda traffic shifting); GCP Cloud Build + Cloud Deploy (promotion pipelines, canary strategies, Skaffold); Azure Pipelines with environments, approvals, deployment strategies (canary, blue-green) and Azure Artifacts. GitHub Actions dominates for code hosting gravity; runners self-hosted for private network/GPU builds with ephemeral isolation.

```
pipeline_lead_time = queue + build + test + scan + deploy   (optimise the bottleneck stage, parallelise tests)
change_failure_rate and deployment_frequency (DORA) measure the system, not individual heroics
```

Caching and parallelism decide developer experience: layer caches, test sharding, affected-target selection in monorepos (Bazel/Nx/Turbo), and merge queues to keep main green without serialising the company.

Release governance scales with risk: trunk-based development with short-lived branches for most services, release branches only where app-store or customer constraints demand them, and change records generated from pipeline metadata instead of manual tickets. Artifact retention keeps signed images and provenance for every production deployment long enough for audit and rollback windows. Pipeline performance is a product metric — queue time, feedback time and flake rate reviewed weekly — because slow pipelines quietly teach engineers to batch changes, which raises change-failure rate more than any single gate lowers it. Small, frequent, automated releases are the safety strategy.

## Worked example

Hypothetical: 300 engineers, monorepo, 80 deploys/day to Kubernetes. GitHub Actions with OIDC to AWS, ephemeral self-hosted runners in VPC, affected-service detection so a commit builds only impacted images, test sharding across 16 runners (45 min → 6 min), image scan + sign, Argo CD syncs staging automatically, production via progressive rollout (5% → 25% → 100% with error-rate gates). DORA tracking: deployment frequency, lead time, change failure rate (~8%), time to restore. Flaky tests quarantined automatically after 3 flakes with a 7-day fix SLA; a flaky suite that blocks deploys trains engineers to bypass gates.

Build reproducibility strengthens every gate: pinned base images and dependency lockfiles, deterministic tool versions, and provenance tying artifact to commit and builder identity, so a scan result or signature actually describes the thing being deployed.

## Comparisons & trade-offs

| Dimension | GitHub Actions | AWS native | GCP native | Azure Pipelines |
|---|---|---|---|---|
| Build | Hosted/self-hosted runners | CodeBuild | Cloud Build | Microsoft/self-hosted agents |
| Deploy | Via tools (Argo, kubectl) | CodeDeploy blue/green | Cloud Deploy promotion | Environments, strategies |
| Cloud auth | OIDC federation | IAM roles | WIF | Federated credentials |
| Strength | Ecosystem, code proximity | AWS integration | GKE/Cloud Run flow | Enterprise governance, boards |
| Watch-out | Runner security, cost at scale | Console sprawl | Smaller action ecosystem | YAML complexity |

## Failure modes & traps

Long-lived cloud keys in CI secrets; pipeline scripts curling unpinned tools from the internet; scan gates waived permanently; building separate artifacts per environment; deploy credentials able to modify pipeline definitions; self-hosted runners persistent and shared across repos (cross-contamination); no rollback automation so failed deploys wait for humans.

## Interview follow-ups

**Q: Secure GitHub Actions to cloud?** A: OIDC federation with subject claims scoped to repo/environment, short-lived tokens, least-privilege roles, pinned action versions by SHA.

**Q: Monorepo pipeline scaling?** A: Affected-target graphs, remote build cache, merge queues, test impact analysis; split pipelines per deployable unit.

**Q: Where do database migrations run?** A: As a pipeline stage with expand-contract discipline, backward-compatible schema first, gated separately from app rollout.

**Q: Rollback strategy?** A: Redeploy previous signed digest (fast, known), feature flags for behaviour, migrations designed reversible or forward-fixable.

**Q: Pipeline as compliance evidence?** A: Signed provenance, scan reports, approval records retained and queryable per artifact digest.

## Cheat sheet

- Build once, sign, promote the same digest through environments.
- OIDC federation for CI cloud access; no stored keys.
- Gates: tests, SAST/SCA/secrets/IaC scans, policy with expiring waivers.
- Progressive delivery with automated rollback on SLO signals.
- DORA metrics + flaky-test discipline keep the factory honest.

## Primary sources


- AWS Documentation, What Is AWS Control Tower? (landing zone, controls, Account Factory): https://docs.aws.amazon.com/controltower/latest/userguide/what-is-control-tower.html
- Google Cloud Documentation, Landing zone design in Google Cloud: https://cloud.google.com/architecture/landing-zones
- Microsoft Learn, Comparing AKS with other Azure container options (AKS Automatic, Container Apps, Functions): https://learn.microsoft.com/en-us/azure/aks/compare-container-options-with-aks

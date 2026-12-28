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

## Deep dive — derivations, edge cases and decision rules

### Runner queueing and the flake-rate tax

Pipeline capacity obeys queueing maths: if jobs arrive at rate $\lambda$ and each occupies a runner for $d$ minutes, required runners at utilisation $\rho$ are $c = \lambda d / \rho$, and wait time grows as $\rho/(1-\rho)$. Running a runner fleet (GitHub Actions, CodeBuild, Cloud Build, Azure Pipelines agents) at $90\%$ utilisation therefore guarantees long queues at exactly the moments everyone pushes — Monday mornings and release days. Test sharding follows Amdahl's law: with serial fraction $s$ (setup, image pull, reporting), speedup on $n$ shards is

$$S(n) = \frac{1}{s + (1-s)/n}, \qquad \Pr[\text{green run}] = (1-f)^{k}$$

where $f$ is per-test flake probability and $k$ the test count. The second formula is brutal: $5{,}000$ tests each flaking with probability $0.001$ give a green-run probability of $e^{-5} \approx 0.7\%$, so the suite is effectively always red and engineers learn to merge on red.

### Second example: payments platform pipelines

Consider a hypothetical payments company with $220$ engineers merging $180$ pull requests/day, each triggering a $14$-minute pipeline. Runner demand is $180 \times 14 = 2{,}520$ runner-minutes/day; spread over a $10$-hour working day that is $4.2$ runners at $\rho=1$, but arrivals cluster, with $40\%$ landing in two peak hours, demanding about $17$ runners to keep peak $\rho$ near $0.7$. Sensitivity: sharding tests $8$-ways cuts the test stage from $9$ minutes to about $2$ minutes including serial setup ($s \approx 0.15$ gives speedup near $3.9\times$, not $8\times$), reducing pipeline time to $7$ minutes and peak runner need to roughly $9$. If flake rate is $0.05\%$ per test across $3{,}000$ tests, green probability is $e^{-1.5} \approx 22\%$, so most merges need a rerun, doubling effective runner demand and adding a median $7$-minute delay; quarantining the worst $20$ tests typically recovers most of that. Signing and scanning stages add fixed minutes that cannot be sharded away, so their placement — parallel with tests, not after — decides whether security gates feel free or punitive.

### Supply-chain and pipeline edge cases

OIDC federation scoped too broadly (any branch, any repo in an org) lets a compromised feature branch assume production deploy roles. Cache poisoning across pull requests from forks can inject malicious build artifacts into trusted pipelines. Scan gates with permanent waivers become audit liabilities; waivers need expiry and owners. Self-hosted runners that persist between jobs leak credentials and filesystem state across repositories. Building artifacts per environment invalidates the signature chain: the scanned image is not the deployed image, and provenance attestations describe a fiction.

### Decision rules

- If peak runner utilisation exceeds $0.75$, then add capacity or shard tests before adding pipeline stages; queues will otherwise dominate lead time.
- If green-run probability falls under $80\%$, then fund flake quarantine as a capacity project, since reruns are consuming the fleet.
- If a scan or sign stage cannot run parallel to tests, then budget its full duration in lead-time targets and resist making it optional.
- If OIDC subject claims are not scoped to repo plus environment, then treat the deploy role as exposed and rescope before the next release.

Merge queues change pipeline economics in monorepos. Without one, $30$ pull requests each tested against a slightly stale main can merge into a broken combination, and the ensuing revert storm costs more runner time than the queue would have. With a queue, speculative parallel testing keeps throughput high while guaranteeing the merged result was tested as a whole. The metric to watch is time from approval to merge; if it exceeds an hour at peak, engineers batch larger changes to amortise the wait, and change size — the strongest predictor of failure — grows accordingly.

### Sources

- [AWS IAM OIDC identity providers](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_providers_create_oidc.html)
- [Google Cloud Workload Identity Federation](https://cloud.google.com/iam/docs/workload-identity-federation)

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

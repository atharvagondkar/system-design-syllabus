---
title: GitOps and progressive delivery: Argo CD/Flux, blue/green, canary, feature flags
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 448
---
# GitOps and progressive delivery: Argo CD/Flux, blue/green, canary, feature flags

> 18.4 IaC, CI/CD & release engineering · Priority P0

## Definition

GitOps uses a Git repository as the desired-state source that agents (Argo CD, Flux) continuously reconcile into clusters; progressive delivery (blue/green, canary, feature flags) controls how new versions meet production traffic. Together they make releases declarative, auditable and reversible.

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           |   Argo CD/Flux, blue/green, canary,    |
           |             feature flags              |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

Push-based deploys ask "did the script succeed?"; GitOps asks "does reality match Git, continuously?" Drift becomes visible and self-healing. Progressive delivery then limits blast radius: a bad release meets 1% of traffic and automated rollback, not 100% and a pager.

## How it works

- **Argo CD**: Application/ApplicationSet CRDs, sync waves and hooks, health assessment, multi-cluster management, SSO/RBAC, image updater; app-of-apps pattern for bootstrapping platform components.
- **Flux**: GitOps toolkit controllers (source, kustomize, helm), notification/alerting, image automation; lighter, composable, CNCF-graduated like Argo.
- **Progressive delivery**: Argo Rollouts / Flagger implement canary and blue/green with metric analysis (Prometheus queries on error rate/latency) and automatic promotion/abort; cloud-native equivalents: CodeDeploy traffic shifting, Cloud Deploy canary, Azure App Service slots / Container Apps revisions.
- **Feature flags**: LaunchDarkly/Unleash/Flagsmith or cloud config (AppConfig, Firebase Remote Config, Azure App Configuration) decouple deploy from release — dark launches, targeted cohorts, kill switches. Flags are debt: each needs an owner and removal date.

Repository design: separate app code repos from environment config repos (or per-env directories), promotion = pull request changing image digest/tag in the target environment, CODEOWNERS approval for production. Secrets never in Git plaintext — External Secrets/Sealed Secrets/SOPS with KMS encryption.

```
canary_analysis: promote if error_rate_canary ≤ error_rate_baseline + ε over window W with min samples N
rollback_time ≈ detection_window + sync_time   (automated: minutes; manual: pager-dependent)
```

Blue/green suits stateful or hard-to-canary changes (full environment switch, instant rollback, double capacity cost); canary suits stateless services with good metrics; feature flags suit behaviour changes and experiments. Database schema changes use expand-contract so both versions run against one schema during transition.

Environment promotion discipline prevents GitOps from becoming fast chaos: the same digest flows dev to stage to prod, configuration differences are explicit overlays (Kustomize/Helm values) reviewed in diffs, and production sync windows respect change freezes where the business requires them. Application health assessment must understand custom resources — a sync that reports success while the workload crash-loops is false confidence — so health checks cover deployments, rollouts and key operators. Audit questions become trivial: who approved this digest, when did it sync, what changed — all answered from Git and controller history without log archaeology.

## Worked example

Hypothetical: 120 services on EKS, weekly releases becoming daily. Argo CD ApplicationSets generate per-service apps across dev/stage/prod clusters from one template; image updater proposes digest bumps to staging automatically, production promotion via PR with required review. Argo Rollouts canary: 5% for 10 min → analysis on 5xx rate and p95 latency vs baseline → 25% → 100%, abort rolls back automatically. Feature flags gate two risky features independently of deploys. Incident review metric: mean time to rollback drops from 40 minutes (manual kubectl) to under 5 (abort + sync), and every production state is answerable from Git history during audits.

Rollback drills belong on the calendar: abort a canary and revert a production sync in staging quarterly, timing the whole path, because an untested rollback is a theory that fails during the incident it was designed for.

## Comparisons & trade-offs

| Dimension | Argo CD | Flux | Cloud-native deploy |
|---|---|---|---|
| Model | Application CRDs, UI | Toolkit controllers | Pipeline-driven (CodeDeploy etc.) |
| Multi-cluster | ApplicationSets, cluster secrets | Per-cluster bootstrap, fleet patterns | Per-cloud constructs |
| Progressive delivery | Argo Rollouts | Flagger | Traffic shifting in service |
| Strength | Visibility, adoption | Composability, lightness | Managed integration |
| Watch-out | RBAC/scale tuning | More assembly required | Cloud-specific semantics |

## Failure modes & traps

Git repo write access equals production access — protect it accordingly; auto-sync to production without analysis gates; canary metrics too noisy or windows too short, promoting bad releases; feature flags never removed, combinatorial testing explosion; secrets committed to config repos; drift self-heal fighting emergency manual fixes during incidents (document sync pause procedure).

## Interview follow-ups

**Q: GitOps vs pipeline push deploys?** A: GitOps for continuous reconciliation, audit and drift control; push for imperative steps (migrations, smoke tests) — many estates combine both.

**Q: Canary analysis design?** A: Compare canary vs baseline on error rate, latency, saturation with minimum sample sizes; abort thresholds conservative early, tuned from incident history.

**Q: Emergency hotfix path?** A: Expedited PR with break-glass approval, same pipeline gates compressed not skipped, post-incident review of the bypass.

**Q: Multi-cluster promotion?** A: Environment rings (dev → stage → prod clusters/regions), promotion PRs per ring, soak time between rings for platform changes.

**Q: Flag vs canary choice?** A: Canary validates the build under real load; flags validate behaviour for cohorts and provide kill switches — use both for high-risk changes.

## Cheat sheet

- Argo CD / Flux reconcile Git desired state; promotion = reviewed digest change.
- Canary with metric analysis and auto-abort; blue/green for instant switch at 2× capacity.
- Feature flags decouple release from deploy; every flag has owner + expiry.
- Expand-contract schemas so old/new versions coexist.
- Protect config repos like production — because they are.

## Primary sources


- AWS Documentation, What Is AWS Control Tower? (landing zone, controls, Account Factory): https://docs.aws.amazon.com/controltower/latest/userguide/what-is-control-tower.html
- Google Cloud Documentation, Landing zone design in Google Cloud: https://cloud.google.com/architecture/landing-zones
- Microsoft Learn, Comparing AKS with other Azure container options (AKS Automatic, Container Apps, Functions): https://learn.microsoft.com/en-us/azure/aks/compare-container-options-with-aks

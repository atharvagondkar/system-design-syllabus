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

## Deep dive — derivations, edge cases and decision rules

### Canary statistics: how long until a signal is real

A canary comparing error rates $p_1$ (baseline) and $p_2$ (canary) needs enough samples to distinguish a regression from noise. For a two-proportion test at $95\%$ confidence and $80\%$ power, required samples per arm are roughly

$$n \approx \frac{16\,\bar{p}(1-\bar{p})}{(p_2-p_1)^2}, \qquad T_{detect} = \frac{n}{\text{canary rps}}$$

Detecting a doubling from $0.5\%$ to $1.0\%$ errors needs about $n \approx 16 \times 0.0075 / 0.005^2 \approx 4{,}800$ requests per arm; detecting a subtler rise from $0.5\%$ to $0.6\%$ needs about $120{,}000$ per arm, twenty-five times more, because sample size scales with the inverse square of effect size. Argo Rollouts, Flagger, CodeDeploy, and Cloud Deploy analysis windows that ignore this either promote on noise or wait forever. Feature flags change the unit of analysis: exposure is per user, not per request, so a flag affecting $1\%$ of users who each make $50$ requests/day accumulates evidence fifty times faster per exposed user, but correlated requests from the same user violate independence assumptions.

### Second example: checkout service canary

Suppose a hypothetical checkout service handles $900$ requests/second with baseline error rate $0.4\%$. A $5\%$ canary receives $45$ rps; to detect a doubling to $0.8\%$ needs roughly $16 \times 0.006 / 0.004^2 = 6{,}000$ canary requests, about $133$ seconds of traffic — a $10$-minute analysis window is comfortably powered. Sensitivity: at overnight traffic of $60$ rps total, the $5\%$ canary gets $3$ rps and the same detection needs $33$ minutes, so a fixed $10$-minute window promotes with weak evidence; the rollout should extend windows automatically at low traffic or deploy during representative load. If the regression is latency rather than errors — p95 rising from $300$ ms to $330$ ms with standard deviation $250$ ms — detecting a $30$ ms shift needs on the order of $16 \times 250^2/30^2 \approx 1{,}100$ samples per arm, faster than the error test, which is why latency gates often fire first. Blue/green avoids sampling maths by switching fully, but pays double capacity and still needs the same statistical discipline during the bake period before the old version is terminated.

### GitOps-specific failure shapes

Auto-sync with self-heal fights incident responders who scale or patch manually, reverting their fix mid-outage unless sync pause is rehearsed. Image updater loops can churn commits and trigger sync storms across clusters. A compromised config repository is a production compromise with audit-trail cosmetics. Feature-flag combinations explode: $20$ independent flags imply about a million combinations, of which CI tests a handful, so flag interactions become untested production states. Rollback by Git revert fails when the bad release also migrated data or registered a new schema version that the old code rejects.

### Decision rules

- If canary traffic cannot reach the computed $n$ within the analysis window, then extend the window or raise canary percentage; never promote on underpowered data.
- If baseline error rate is under $0.1\%$, then gate on latency and saturation signals too, because error-rate detection will be too slow.
- If a flag has no owner or removal date, then block its creation in review; flag debt compounds combinatorially.
- If rollback requires data reversal, then classify the release as blue/green with replication, not a canary, however small the code change looks.

Progressive delivery also needs a defined abort authority. Automated analysis should halt promotion without human approval, while resuming after an abort should require a named owner to review the signal that fired. Teams that let anyone override a failed canary analysis under deadline pressure have a dashboard, not a gate. Record overrides in the release log and review them monthly; a pattern of overrides usually means thresholds are miscalibrated for that service, which is fixable, or that delivery pressure is overriding safety, which leadership should see plainly.

### Sources

- [AWS CodeDeploy user guide](https://docs.aws.amazon.com/codedeploy/latest/userguide/welcome.html)
- [Azure Container Apps revisions](https://learn.microsoft.com/en-us/azure/container-apps/revisions)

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

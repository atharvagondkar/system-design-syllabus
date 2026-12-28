---
title: Well-Architected frameworks compared (AWS/GCP/Azure) and architecture reviews
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 458
---

## Definition

A Well-Architected framework is a vendor-published set of design principles, pillars, and review questions used to audit a workload against accumulated operational experience. AWS Well-Architected has six pillars: operational excellence, security, reliability, performance efficiency, cost optimisation, and sustainability. Google Cloud's Architecture Framework covers system design, operational excellence, security/privacy/compliance, reliability, cost optimisation, and performance optimisation. Microsoft's Azure Well-Architected Framework has five pillars: reliability, security, cost optimisation, operational excellence, and performance efficiency. An architecture review is the working session that applies one of these frameworks to a specific system and produces prioritised findings, not a slide tour.

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           |  Well-Architected frameworks compared  |
           |    (AWS/GCP/Azure) and architecture    |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

These frameworks are checklists distilled from thousands of postmortems. Their value is not the pillar names, which everyone can recite, but the forcing function: each question demands evidence. "Are backups tested?" is answered with the date of the last restore drill and its measured recovery time, not with the existence of a backup job. Used well, a review finds the gap between the architecture diagram and the running system: the single-AZ database behind a multi-AZ front end, the alert nobody owns, the encryption key whose rotation would break the batch job.

## How it works / Formal theory

A review runs in four passes. First, scope one workload and its business criticality, because a marketing site and a payment ledger should not be held to the same recovery objective. Second, walk each pillar's questions and mark risk as high, medium, or none, attaching evidence: dashboards, drill results, policy scans, cost reports. Third, convert high risks into an improvement plan with owners and dates. Fourth, re-review after remediation; a finding without a re-check date decays into folklore.

Each pillar has measurable anchors. Reliability: recovery time objective (RTO), recovery point objective (RPO), and error budget consumption. Security: percentage of identities with least-privilege policies, age of unrotated credentials, time to revoke access. Cost: unit cost per transaction and idle-resource share. Performance: p95/p99 latency against target and saturation headroom. Operational excellence: change failure rate, mean time to restore, runbook coverage for top alerts. Sustainability, where present: utilisation of provisioned capacity and region carbon intensity choices.

```text
risk_score      = impact (1-5) x likelihood (1-5) x exposure (users or revenue share)
review_cadence  = quarterly for critical workloads, at major design change otherwise
finding_closure = evidence of fix + re-test, not a ticket marked done
```

Tooling supports but does not replace judgement: AWS Well-Architected Tool and Trusted Advisor, Azure Advisor and Policy, GCP Active Assist and Security Command Center surface configuration findings automatically. The human review decides which findings matter for this workload's objectives and which are acceptable trade-offs to record explicitly.

## Worked example

Hypothetical: a review of an order platform finds reliability high risk because the database is single-AZ despite a stated RTO of 30 minutes; the last restore test took 3 hours and was 11 months ago. Security is medium: one long-lived access key is 400 days old. Cost is medium: idle development instances are 18% of the bill. The improvement plan sequences the database to Multi-AZ first because it is the only finding that can breach a customer commitment, schedules a restore drill within two weeks to validate the real RTO, rotates and then removes the key, and adds an auto-shutdown schedule for development. Re-review in one quarter checks drill evidence, not intentions. That sequencing, by customer impact rather than by pillar order, is what separates a review from a questionnaire.

## Comparisons & trade-offs

| Framework | Pillars | Distinctive emphasis | Review tooling |
|---|---|---|---|
| AWS Well-Architected | 6, incl. sustainability | Deep question sets, lenses for domains like ML and serverless | Well-Architected Tool, Trusted Advisor |
| Google Cloud Architecture Framework | 6, incl. system design | SRE-flavoured reliability, data and AI guidance | Active Assist, Security Command Center |
| Azure Well-Architected | 5 | Design principles per pillar, workload-oriented guidance | Azure Advisor, Azure Policy |

The overlap is roughly 80%: identity, encryption, redundancy, observability, cost governance. The differences matter at the edges, for example AWS lenses for specific domains or Azure's emphasis on workload design patterns. For a multi-cloud estate, run one internal standard mapped to all three rather than three separate review rituals.

## Failure modes & traps

- Checklist theatre: every question answered "yes" with no evidence, producing a clean report over a fragile system.
- Reviewing the diagram instead of the deployment: drift between infrastructure as code and console changes hides the real configuration.
- Uniform rigour: applying payment-grade recovery targets to internal tools wastes money and teaches teams to ignore the process.
- Findings without owners or dates; the same high risks reappear every quarter.
- Treating framework compliance as regulatory compliance: the pillars support, but do not substitute for, SOC 2, PCI DSS, or sector rules.
- Optimising one pillar in isolation, such as cutting cost by removing the standby that reliability required.

## Interview follow-ups

**Q: How do the three frameworks differ?** A: AWS has six pillars including sustainability and domain lenses; Google adds system design and leans SRE; Azure has five pillars with workload design guidance. Core controls overlap heavily.

**Q: How do you run a review that changes anything?** A: Scope one workload, demand evidence per answer, rank findings by customer impact, assign owners and dates, and re-review closure with re-tests such as restore drills.

**Q: A team says backups are enabled. What do you ask?** A: When was the last restore, into what environment, how long did it take, and did the restored system pass application checks against the RTO and RPO?

**Q: How do you handle a finding the team accepts?** A: Record it as an explicit risk acceptance with an owner, expiry date, and the business reason, so it is a decision rather than an oversight.

**Q: How often should reviews happen?** A: Quarterly for critical workloads and at major architecture changes; automated advisor checks run continuously between human reviews.

## Deep dive — derivations, edge cases and decision rules

### Scoring findings so sequencing is arithmetic

A review produces more findings than a quarter can fix, so rank by expected loss reduction per unit effort. For finding $i$ with annual incident probability $p_i$, loss per incident $\ell_i$ (credits, churn, regulatory exposure), risk-reduction fraction $\rho_i$ from the fix, and effort $e_i$ in engineer-weeks:

$$\text{priority}_i = \frac{p_i \, \ell_i \, \rho_i}{e_i}$$

This expected-value-per-week ranking routinely inverts pillar order: a boring backup-restore gap on a revenue system outranks an elegant performance finding. Evidence quality enters as a discount — a finding asserted without measurement carries wider uncertainty on $p_i$, so the review should spend its first week converting the top five assertions into measurements (drill timings, error-budget burn, key ages) before committing remediation budget. There is also a portfolio effect: findings sharing a root cause, such as no infrastructure as code, should be bundled, because fixing the cause retires several $\rho_i$ terms for one $e_i$. Conversely, double-counting the same outage across reliability and operational-excellence findings inflates its priority; assign each loss scenario to exactly one finding.

### Second example: a claims platform review, sensitivity on probability

Hypothetical: an insurance claims platform review surfaces four high findings. (1) Single-AZ database: $p = 0.25$/yr, $\ell = $ USD 600k, $\rho = 0.85$, $e = 6$ weeks, priority $= 0.25 \times 600 \times 0.85 / 6 \approx $ USD 21.3k per week. (2) Untested restores: $p = 0.10$, $\ell = $ USD 900k, $\rho = 0.7$, $e = 2$, priority USD 31.5k per week — the drill programme goes first despite being "just testing". (3) Idle non-production spend of USD 18k monthly: certain saving, $\rho = 0.8$, $e = 1$, priority USD 172.8k per week annualised, so it is done immediately by whoever is free. (4) Long-lived admin keys: $p = 0.03$, $\ell = $ USD 2M, $\rho = 0.9$, $e = 3$, priority USD 18k per week. Sensitivity: if the database incident probability is really $0.08$ because the AZ record is clean, its priority falls to USD 6.8k and key rotation jumps ahead; if regulators would fine USD 5M over the key finding, its priority triples to USD 45k and it leads the queue. The ranking is only as honest as $p$ and $\ell$, which is why the review records who supplied each number.

### How reviews decay

Findings closed by ticket status rather than re-test reappear next cycle wearing new wording. Advisor-tool output pasted into the report inflates finding counts with configuration trivia while architectural risks go unlisted. Reviewing only the flagship workload leaves the acquired subsidiary's estate unexamined for years. Risk acceptances without expiry dates become permanent by inertia. Scores averaged across pillars hide a single catastrophic pillar behind five healthy ones — report the minimum, not the mean. Finally, a review cadence tied to the calendar rather than to change misses the redesign that invalidated last quarter's conclusions. Reviewers who also own the remediation budget tend to soften findings, so separating assessment from funding, even informally, measurably sharpens the report. Publishing closure evidence where other teams can reuse it turns one workload's fix into a reusable pattern.

### Decision rules

- If a finding's priority exceeds twice the median, then schedule it this quarter with a named owner or record explicit risk acceptance.
- If evidence for a high finding is older than $90$ days, then re-measure before funding remediation.
- If two findings share a root cause, then bundle them and rank the bundle once.
- If any pillar contains an unmitigated customer-commitment risk, then report the workload red regardless of other pillars.
- If a risk acceptance passes its expiry date, then it returns to the finding list automatically at the next review.

### Sources

- [AWS Well-Architected Framework welcome](https://docs.aws.amazon.com/wellarchitected/latest/framework/welcome.html)
- [Microsoft Azure Well-Architected Framework](https://learn.microsoft.com/en-us/azure/well-architected/)

## Cheat sheet

- AWS: 6 pillars, sustainability included, domain lenses. GCP: 6 areas incl. system design. Azure: 5 pillars.
- Evidence beats assertion: drill dates, error budgets, unit costs, key ages.
- Rank by impact x likelihood x exposure; fix customer-commitment risks first.
- Closure = re-test evidence, not a closed ticket.
- Advisors find configuration issues; humans judge workload trade-offs.

## Primary sources


- AWS Documentation, Well-Architected Framework pillars (six pillars): https://docs.aws.amazon.com/wellarchitected/latest/framework/workloads.html
- AWS Documentation, What Is AWS Control Tower? (landing zone, controls, Account Factory): https://docs.aws.amazon.com/controltower/latest/userguide/what-is-control-tower.html
- Google Cloud Documentation, Landing zone design in Google Cloud: https://cloud.google.com/architecture/landing-zones

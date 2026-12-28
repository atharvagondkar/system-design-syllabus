---
title: Handover and operability: runbooks, SLOs, upgrades, customer-owned operations
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 475
---

## Definition

Handover and operability is the transfer of a deployed system, especially a forward-deployed or customer-cloud installation, to the team that will run it day to day, with the runbooks, SLOs, dashboards, upgrade procedures, and escalation paths needed to operate it without its builders. Customer-owned operations means the customer's staff hold the pager for infrastructure and first response, while the vendor supports the product layer under an agreed model. Operability is designed, not documented after the fact: health signals, safe defaults, and rehearsed procedures.

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           |  runbooks, SLOs, upgrades, customer-   |
           |            owned operations            |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

A system is handed over when the receiving team can handle its three worst days, not its demo day: the failed upgrade, the expired certificate, the dependency outage at month-end peak. Documentation that has never been executed by the receiving team is a hypothesis. Real handover includes game days where customer operators run the runbooks while vendor engineers watch silently, because every ambiguity surfaces exactly then, while help is still in the room.

## How it works / Formal theory

Define the operating model explicitly: who monitors what, who is paged for which alert, response-time commitments per severity, vendor escalation path, and change windows. SLOs are agreed per service, availability, latency, data freshness, with error budgets and a policy for what happens when budget burns: feature freeze, reliability sprint, or upgrade priority.

Runbooks follow a fixed shape: symptom, impact, diagnosis steps with exact commands or console paths, mitigation, escalation trigger, and post-incident data to capture. Each alert must link to a runbook; an alert without one is either deleted or becomes the next runbook written. Upgrade procedure: preflight checks, backup verification, staged rollout, health gates, rollback criteria and steps, and a compatibility matrix of supported versions.

```text
operability_score = alerts_with_runbooks / total_alerts
                    x runbooks_rehearsed / runbooks_total
                    x restore_tests_passed / restore_tests_due
error_budget      = (1 - SLO) x window   e.g. 99.9% monthly = about 43 minutes
```

Knowledge transfer is scheduled work: architecture walkthroughs, shadowing during vendor-led incidents, reverse shadowing during customer-led ones, and a named customer owner per subsystem. Access and credentials transfer with least privilege and removal of vendor standing access, replaced by break-glass procedures both sides have tested.

## Worked example

Hypothetical: a vendor hands over an AI claims platform running in an insurer's cloud. The package includes 14 runbooks covering model endpoint throttling, queue backlog, certificate expiry, failed upgrade rollback, and data-sync lag; dashboards for SLO burn, cost per claim, and eval quality drift; and an upgrade rehearsal in staging where the insurer's operators perform the full procedure unaided. Two gaps surface: the rollback runbook assumes a database snapshot step nobody had automated, and the throttling alert pages the wrong team. Both are fixed before go-live. Ninety days later the insurer handles a model-provider outage using the degradation runbook, switching to a secondary model, without vendor involvement; that incident, not the handover meeting, is the proof of transfer.

## Comparisons & trade-offs

| Model | Customer operates | Vendor operates | Fits |
|---|---|---|---|
| Vendor-managed service | Nothing but usage | Everything | SaaS, low customer ops appetite |
| Shared operations | Infra, first response | Product layer, escalations | Customer-cloud deployments |
| Customer-owned | Everything, vendor on call for defects | Fixes and guidance | Regulated, skilled customer teams |
| Build-operate-transfer | Takes over in phases | Initially all, then advisory | Large programmes with skills transfer |

Shared operations fails when the boundary is vague; the RACI per alert and per change type is the actual contract.

## Failure modes & traps

- Runbooks written by builders, never executed by operators, full of assumed context and stale console paths.
- Alerts with no owner or runbook, training operators to ignore the pager.
- SLOs agreed without error-budget policy, so burn has no consequence until breach.
- Upgrade path untested in the customer's environment, first exercised during a security patch under time pressure.
- Vendor standing access left in place after handover, violating the customer's policy and the contract.
- Knowledge concentrated in one customer engineer whose departure re-orphans the system.

## Interview follow-ups

**Q: How do you prove handover worked?** A: Customer operators execute runbooks and an upgrade unaided in rehearsal, then handle a real incident within SLO; documentation alone proves nothing.

**Q: What belongs in a runbook?** A: Symptom, impact, diagnosis with exact steps, mitigation, escalation trigger, and evidence to capture; linked from the alert itself.

**Q: How do SLOs and error budgets govern operations?** A: Budget burn triggers agreed consequences, reliability work or change freeze, before the SLO breaches; 99.9% monthly allows about 43 minutes of downtime.

**Q: Where is the vendor/customer boundary?** A: Explicit RACI per alert and change type: customer owns infrastructure and first response, vendor owns product defects and guidance, with tested break-glass access.

**Q: How do upgrades stay safe in customer-owned ops?** A: Preflight checks, verified backups, staged rollout with health gates, rehearsed rollback, and a supported-version matrix.

Handover also needs a calendar: patch cadence, certificate renewal dates, backup restore test schedule, access review dates, and the next upgrade window, each with a named owner on the receiving side. Operability decays on schedule, so the recurring obligations transfer as dated commitments, not as advice in a closing presentation.

## Deep dive — derivations, edge cases and decision rules

### Burn rate turns SLOs into staffing decisions

An error budget is only useful when converted into a rate. For SLO target $S$ over a $30$-day window, allowed bad minutes are $(1-S)\times43{,}200$, and burn rate compares observed error ratio with the budgeted ratio:

$$
B=\frac{\text{observed error ratio}}{1-S},\qquad T_{exhaust}=\frac{\text{remaining budget fraction}}{B}\times 30\ \text{days}
$$

At $S=99.9\%$, the monthly budget is about $43$ minutes. A dependency degradation causing $2\%$ errors has $B=20$, exhausting a full month of budget in roughly $1.5$ days, which should page immediately rather than wait for a monthly report. Multi-window alerts, such as $B>14$ over one hour and $B>6$ over six hours, separate genuine incidents from brief blips. Handover must transfer these thresholds with the dashboards, because a customer team inheriting only a monthly SLO number will discover breaches after the budget is gone. Equally, toil maths belongs in the operating model: if manual tasks consume more than half of operator time, reliability work starves and the SLO becomes fiction.

### A second handover: retail demand forecasting

Suppose a vendor hands a forecasting platform to a retailer's platform team ahead of peak season. The service runs $240$ nightly batch jobs and serves store-level forecasts to $1{,}800$ shops by $06{:}00$. Freshness SLO is $99\%$ of shops receiving forecasts by deadline over a rolling month, allowing about $7$ missed shop-days per thousand, or roughly $540$ shop-misses monthly across the estate. In rehearsal, operators restore from backup in $52$ minutes against a $60$-minute recovery objective, but only because the rehearsal database is one third of production size; scaling the restore rate implies about $2.6$ hours at full size, breaching the objective. Sensitivity: if data volume grows $40\%$ during peak promotions, restore time approaches $3.6$ hours unless incremental restore or warm standby is funded. If job count doubles through hourly refreshes, alert volume and runbook executions roughly double, so automation of the top three recurring failures must precede handover or the customer team drowns in toil during its first peak.

### Operability gaps that rehearsals expose

Dashboards built for builders show pod restarts and queue depths, while operators need business impact: shops missing forecasts, claims stalled, orders delayed. Runbooks referencing vendor-internal tools are useless after access removal; every step must run with customer credentials. Escalation paths fail when named individuals change roles, so contacts need role-based aliases tested quarterly. Upgrade rehearsals in staging miss production data volume, licence limits, and network policy differences. Knowledge transfer sessions without reverse shadowing produce confidence without competence, and the gap surfaces during the first night incident.

### Handover acceptance rules

- If burn rate exceeds $14$ over one hour, then page the owning team immediately; do not wait for monthly SLO reporting.
- If restore rehearsal at production scale exceeds the recovery objective, then handover is incomplete until warm standby or faster restore is proven.
- If any alert lacks a runbook link or a named owning role, then delete the alert or write the runbook before go-live.
- If manual toil exceeds $50\%$ of operator hours for two consecutive months, then fund automation before accepting new scope.
- If customer operators cannot complete an upgrade and rollback unaided in staging, then extend reverse shadowing rather than signing acceptance.

Cost operability transfers too: customer teams need budget alerts, unit-cost dashboards, and authority to shed low-priority workloads, otherwise the first traffic spike becomes a finance incident. Include a monthly operations review template covering SLO burn, toil, upgrade status, certificate expiry, and upcoming capacity risks, chaired by the customer owner with vendor attendance by invitation. That rhythm keeps handover alive after the initial transfer team disperses.

### Sources

- [Amazon EKS user guide](https://docs.aws.amazon.com/eks/latest/userguide/what-is-eks.html)
- [Azure Kubernetes Service introduction](https://learn.microsoft.com/en-us/azure/aks/intro-kubernetes)

## Cheat sheet

- Handover = operators can run worst days unaided, rehearsed not documented.
- Every alert links a runbook; every runbook has an owner and a rehearsal date.
- SLOs need error-budget consequences agreed in advance.
- RACI per alert/change type is the real operating contract.
- Remove vendor standing access; test break-glass both ways.

## Primary sources


- AWS Documentation, Amazon Bedrock AgentCore overview (Harness, Runtime, Gateway, MCP/A2A): https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/what-is-bedrock-agentcore.html
- AWS Documentation, Agentic AI Lens guardrails/evaluations (Bedrock Guardrails, AgentCore Evaluations/Observability): https://docs.aws.amazon.com/wellarchitected/latest/agentic-ai-lens/agentsec04-bp01.html
- Google Cloud Documentation, Gemini Enterprise Agent Platform name changes (Vertex AI -> Agent Platform, Agent Engine -> Agent Runtime, Vertex AI Search -> Agent Search, Vector Search 2.0 -> Agent Retrieval): https://cloud.google.com/gemini-enterprise-agent-platform/vertex-ai-name-changes
- Google Cloud Documentation, Configure Model Armor on a gateway (Agent Gateway guardrails): https://cloud.google.com/gemini-enterprise-agent-platform/govern/configure-model-armor
- Microsoft Learn, Microsoft Foundry capability reference (models, agents, observability, guardrails): https://learn.microsoft.com/en-us/azure/foundry/concepts/capability-reference
- Microsoft Learn, What is Foundry IQ? (Azure AI Search is now Foundry IQ; agentic retrieval): https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/what-is-foundry-iq
- Model Context Protocol, Architecture overview (host/client/server, `server/discover`, deprecations): https://modelcontextprotocol.io/docs/draft/learn/architecture
- Model Context Protocol Blog, The 2026-07-28 Specification (stateless core, MRTR, Tasks extension, CIMD/DCR, deprecations): https://blog.modelcontextprotocol.io/posts/2026-07-28/
- Agent2Agent Protocol Specification (latest released 1.0.0; Agent Card, operations, bindings, task states): https://a2a-protocol.org/dev/specification/
- Agent2Agent Protocol Specification 0.3.0 (legacy method/state names, for migration contrast): https://a2a-protocol.org/v0.3.0/specification/

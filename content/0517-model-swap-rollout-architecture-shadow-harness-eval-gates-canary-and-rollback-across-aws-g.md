---
title: 'Model-swap rollout architecture: shadow harness, eval gates, canary and rollback across AWS, GCP and Azure'
group: 17 · Latest AI systems design
order: 517
---
# Model-swap rollout architecture: shadow harness, eval gates, canary and rollback across AWS, GCP and Azure

> 17.3 Agent harness, context & memory engineering

## Definition

Model-swap rollout architecture is the serving design that lets a production agent change its underlying model without a flag-day: the model becomes versioned configuration behind a gateway, a shadow harness replays live or recorded traffic against the candidate model with side effects sandboxed, offline golden-set eval gates and online canaries by tenant or cohort measure the delta, trace diffing hunts the silent couplings (tool formats, compaction timing, skill triggering, stop behaviour), per-model token and cost budgets are enforced, and rollback restores the prior model-plus-knob bundle atomically. The design assumes portability is contested — harnesses are partly model co-designs, so re-tuning is expected and budgeted, not treated as failure. Deployment maps onto managed services on all three clouds: AWS Bedrock with CloudWatch, GCP Vertex AI with Cloud Trace, Azure AI Foundry with Application Insights, with the gateway, eval store and trace schema kept portable so the rollout machinery itself does not become the lock-in.

> Evidence note: built from public LinkedIn posts paraphrased 2026-12-29; author claims are labelled unverified and are starting points, not authority. Worked examples use hypothetical numbers, labelled as such, unless a source is named.

## Intuition

A flag-day model swap is a bet placed with production traffic. The architecture in this lesson converts it into a sequence of reversible, measured steps, each of which can stop the rollout cheaply: shadow replay catches format and compaction breakage with zero user impact, the offline gate catches quality regression on known tasks, the canary catches workload shapes the golden set missed, and rollback is a configuration flip rather than an incident. The subtle point is what gets versioned together: model alone is not a deployable unit, because thresholds, trigger descriptions and stop rules were tuned around it. The bundle — model plus coupled knobs — is the unit of rollout and rollback, and every trace carries the bundle version so any answer can be attributed to exactly the configuration that produced it.

## How it works / Formal framework

- **Model as versioned config behind a gateway.** Routing by tenant/cohort/percentage, bundle version (model + coupled knobs) pinned per request and stamped on traces; no code deploy to swap or roll back.
- **Shadow harness with sandboxed side effects.** Candidate bundle replays live or recorded traffic; tool calls stubbed, idempotent or read-only; outputs compared on success proxies, format errors, compaction events and cost.
- **Offline gate, then online canary.** Golden-set gate with pre-committed delta before any user sees the candidate; canary by cohort with guardrails on success, interventions, latency and cost per successful task.
- **Trace diffing for silent couplings.** Format-error rate, skill-load rate, compaction frequency, stop reasons and turns-to-complete compared bundle-to-bundle; anomalies block promotion even if headline success holds.
- **Atomic rollback and deprecation drills.** Rollback flips the bundle pointer; drills rehearse forced migration on a calendar, measuring time and effort so exit cost is a known number.

The quantitative spine is:

$$\text{promote iff }\Delta_{\text{golden}}\ge -\delta_{\text{gate}}\ \wedge\ \text{guardrails}_{\text{canary}}\ \text{hold}\qquad \text{bundle}=(\text{model},\text{thresholds},\text{triggers},\text{stop rules})$$

Promotion is a conjunction, not an average: the offline delta must clear the gate and every online guardrail must hold. A candidate that is cheaper but doubles interventions fails, however good its benchmark looks.

## Diagram

```text
Gateway routes by bundle version
        |
        v
Shadow harness replay, side effects sandboxed
        |
        v
Offline golden-set eval gate
        |
        v
Canary by cohort with guardrails
        |
        v
Promote or atomic rollback of bundle
```

## Worked example

Hypothetical worked example (illustrative numbers only). An agent platform serves 40,000 tasks a day across 120 enterprise tenants. Candidate bundle B (new model, re-scaled compaction threshold, two rewritten skill descriptions, format adapter) shadows live traffic for a week: format-error rate 0.4% versus 0.3% baseline, skill-load rates within a point, projected cost per successful task down 22%. Offline gate on the 600-task golden set: success 81.2% versus 82.0% baseline, inside the pre-committed 2-point delta. Canary at 5% of tenants for three days holds guardrails on interventions and latency; promotion steps 25%, 50%, 100% over a week, each step gated. A later tokenizer change in the candidate spikes format errors in shadow before reaching users, and rollback of one tenant cohort is a bundle-pointer flip measured in minutes. The quarterly deprecation drill — full migration to the alternate provider in a staging tenant — completes in 5 engineer-days, which is the number procurement actually files.

## Comparisons & trade-offs

| Approach | Strength | Weakness | When it wins |
|---|---|---|---|
| Flag-day swap | Simplest possible change | Production traffic runs your eval; rollback is an incident | Prototypes and internal tools only |
| Shadow + gate + canary + bundle rollback | Reversible, measured, attributable | Gateway, replay and eval infrastructure to build | Production agents, enterprise tenants |
| Per-tenant pinned models forever | No tenant ever surprised | Version sprawl, deprecations force rushed migrations | As a canary stage, not an end state |
| Dual-run everything permanently | Both routes always warm | Double cost and doubled re-tuning surface | High-assurance niches with budget to match |

Cloud choice changes service names, not the design: gateway, shadow replay, eval store, trace analytics and bundle config exist on AWS, GCP and Azure. Keep schemas and policy portable so the rollout system is not itself the lock-in.

## Failure modes & traps

- Versioning the model but not its coupled knobs, so rollback restores a combination that never actually ran.
- Shadow replay with live side effects: duplicate emails, double charges and poisoned state from a candidate that was never promoted.
- Canarying by request instead of cohort, contaminating sessions and hiding tenant-level effects.
- Promoting on headline success while format-error, compaction or intervention guardrails deteriorate underneath.
- Skipping deprecation drills until a vendor forces migration on their timeline, not yours.

## Interview follow-ups

**1. How do you sandbox shadow side effects?**
Stub write tools, replay reads against snapshots, idempotency keys where writes must execute, and a hard egress policy for the shadow route; compare intended actions, not executed ones.

**2. Golden set versus canary: which catches what?**
Golden set catches known-task regression cheaply and repeatably; canary catches workload shapes, tenant quirks and cost behaviour the set missed. Neither substitutes for the other.

**3. Multi-tenant fairness during canary?**
Cohort selection stratified by tenant size and workload, per-tenant guardrails, instant per-tenant rollback; no tenant becomes the unconsented test bed.

**4. What breaks first at 10x traffic?**
Shadow replay cost and trace volume; sample shadow traffic, aggregate trace diffs, and keep bundle config reads cached at the gateway.

**5. Where do credentials for the alternate provider live?**
In the cloud secret manager with per-route scoping and audit, approved through the same security review as the primary — an unapproved exit route is not an exit.

## Mastery check

- Draw the gateway/shadow/gate/canary/rollback path with bundle versioning.
- Specify promotion as gate-plus-guardrails with pre-committed deltas.
- Map the design to AWS, GCP and Azure managed services.
- Plan a deprecation drill that prices exit in days and engineer-days.

## Sources

- Prince Goutam, 2026-12-24, seed post: agent as a whole system, 10 components, hedged model-swap claim — https://lnkd.in/p/dXjWMdHW (author claims unverified)
- Handle quandang13 (display name unverified), 2026-04-17, counter-argument: harnesses are model co-designs, not portable — https://www.linkedin.com/posts/quandang13_someone-told-me-you-need-to-read-the-output-activity-7450841852896862208-z-xu (author claims unverified; cited benchmark figure not independently verified)
- Re-verify fast-changing vendor, library and pricing claims against primary documentation; treat reported numbers as author claims until replicated on your own workload and model.

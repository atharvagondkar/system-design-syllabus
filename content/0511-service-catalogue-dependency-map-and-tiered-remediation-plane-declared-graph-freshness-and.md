---
title: 'Service-catalogue dependency map and tiered remediation plane: declared graph, freshness and earned autonomy'
group: 17 · Latest AI systems design
order: 511
---
# Service-catalogue dependency map and tiered remediation plane: declared graph, freshness and earned autonomy

> 17.4 Incident / RCA agent systems

## Definition

Two systems decide whether an incident agent's reasoning touches reality. The service-catalogue dependency map is the declared graph of services, owners, dependencies and tiers, maintained as data — Khoj.AI sources its dependency graph from the service catalogue refreshed nightly rather than rebuilding it from possibly gappy traces. Declared beats observed for investigation: traces show where traffic flowed recently under sampling, missing quiet dependencies, new services and failure-only paths, while the catalogue states what the organisation believes exists and who owns it. The tiered remediation plane is the execution counterpart: an allowlist registry of actions the agent may propose or perform, each with blast-radius limits, reversibility and rollback, approval binding to the exact action and arguments, audit trail and kill switch — with autonomy tiers (propose, ask, act-and-report) earned per action class. Khoj's remediation is described as tiered and approval-gated, graduating toward autonomy as trust is earned; vendor vocabularies converge on the same ladder (Suggest/Recommend/Act, Propose/Ask/Run-and-Report).

> Evidence note: built from the Meesho Khoj.AI engineering blog (primary source) plus public LinkedIn posts paraphrased 2026-12-29. Accuracy, MTTR and hours-saved figures are author/vendor-reported and are **not comparable** across systems — ground truth, alert mix, lab vs production, and diagnosis vs remediation all differ. Worked examples are hypothetical unless a source is named.

## Intuition

An agent investigating without a trustworthy map reasons over whatever the traces happened to sample. It misses the batch job that only runs hourly, the fallback path that only activates during failure, the new service with no traffic yet — and it cannot answer the operationally decisive questions: who owns this, what tier is it, what breaks if I touch it? The catalogue answers those, but only if freshness is engineered: a nightly refresh is a staleness bound to state, not a detail to hide, and drift between declared and observed graphs is itself a signal worth alerting on. Remediation has the mirror-image problem. Diagnosis errors waste minutes; action errors cause incidents. So the execution plane treats every action as a governed capability: registered, parameterised, bounded, reversible where possible, approved against exact arguments (not a vague intent the agent can reinterpret), audited immutably, and promoted through autonomy tiers only on repeated approved success — with demotion on recurrence. The map tells the agent what it is touching; the plane decides whether it may.

## How it works / Formal framework

- **Catalogue as source of truth, with provenance.** Services, owners, dependencies, tiers, runbook links and change feeds declared in the catalogue; refresh cadence and per-edge provenance stated. Observed-from-traces edges supplement, never silently override, declared ones.
- **Freshness and drift as first-class signals.** Staleness labelled in every verdict that uses the graph; declared-vs-observed drift reported to owning teams; blast-radius traversal bounded by depth, tier and fan-out caps so a hub service does not explode the investigation.
- **Read path that survives partial outage.** Catalogue cached at the agent with TTL and version; investigation continues on a labelled-stale graph when the catalogue service is down, rather than failing or hallucinating topology.
- **Remediation registry and tiers.** Each action class registered with parameters, blast-radius limit, reversibility, rollback procedure and tier: propose-only, approve-then-act, act-and-report. Promotion needs repeated approved successes; demotion is automatic on failure or recurrence.
- **Approval binding, audit, kill switch.** Approval binds to exact action plus arguments plus target, expires quickly, and is recorded with evidence. Every execution writes an immutable audit record; a kill switch halts the plane without halting investigation or alerting.

The quantitative spine of the decision is:

$$\text{blast radius}(\text{action})\le\text{limit}(\text{tier})\qquad \text{promote iff } \text{approved successes}\ge N\ \land\ \text{recurrences}=0$$

Autonomy is arithmetic, not vibes: an action may act alone only when its bounded blast radius fits its tier limit and its evidence balance — approved successes without recurrence — clears a threshold set in advance. Either condition failing demotes it, automatically.

## Diagram

```text
Service catalogue: declared graph, owners, tiers
        |
        v
Nightly refresh + drift detection vs observed
        |
        v
Investigation traverses bounded blast radius
        |
        v
Remediation registry: tier per action class
        |
        v
Approval bound to exact action, audit, rollback
```

## Worked example

Hypothetical worked example (illustrative numbers only). An agent proposes restarting a service to clear a memory leak. The catalogue says the service is tier-1, owned by payments, with 14 declared dependents; observed traces show only 9, because a fraud-check fallback path carries traffic only during provider outages — exactly the path a restart during an incident would break. Because the declared graph governs, blast radius is computed on 14 dependents, the action's tier limit for act-and-report is exceeded, and the proposal routes to approve-then-act with the dependent list attached. The approver sees the fallback dependency, chooses a rolling restart instead, and the audit record captures action, arguments, evidence and approver. Separately, drift detection flags that three declared edges have shown no traffic in 30 days and two observed edges are undeclared; owning teams get hygiene tasks, and the graph the next investigation uses is better. Over a quarter, 'restart stateless worker' earns act-and-report after 40 approved successes with no recurrence, while 'rollback deploy' remains approve-first — the ladder reflecting evidence and blast radius, not launch-day optimism.

## Comparisons & trade-offs

| Approach | Strength | Weakness | When it wins |
|---|---|---|---|
| Catalogue-declared graph (Khoj-style) | Owners, tiers, quiet/fallback paths present; governable | Hygiene burden; staleness between refreshes | Investigation and blast-radius decisions |
| Trace-observed graph only | Always reflects recent traffic; zero upkeep | Sampling gaps; missing quiet/new/failure paths; no owners | Supplement and drift detection |
| Tiered remediation with earned autonomy | Action risk bounded per class; trust compounds | Registry and approval UX to build | Any agent that touches production |
| Binary autonomous/manual switch | Simple to explain | One bad action or permanent bottleneck | Never for production remediation |

Catalogue and remediation plane are the same investment seen from two sides: knowing what exists and who owns it, and governing what may be done to it. Teams that skip the catalogue get investigations that miss fallback paths; teams that skip the plane get either a read-only advisor forever or an ungoverned actor. Both are platform work with owners, not prompt work.

## Failure modes & traps

- Rebuilding the dependency graph from sampled traces and treating missing edges as absent dependencies.
- Catalogue staleness hidden from verdicts; a nightly graph presented as live truth during a fast-moving incident.
- Approval granted to an intent ('fix the pool') rather than exact action, arguments and target, letting execution drift from what was approved.
- Autonomy promoted product-wide after a good month, instead of per action class on evidence with automatic demotion.
- No rollback or kill switch rehearsed before the first autonomous action; untested reversibility is not reversibility.

## Interview follow-ups

**1. Declared catalogue graph or trace-derived graph for investigation?**
Declared as source of truth — owners, tiers, quiet and fallback paths — refreshed on a stated cadence, with observed edges for drift detection and staleness labelled in verdicts.

**2. How fresh must the catalogue be?**
Freshness is a stated bound matched to change rate: nightly refresh plus change-event updates for deploys/flags, cached read path with TTL, drift alerts to owners. Verdicts carry graph version and age.

**3. Design the remediation approval flow.**
Registry of action classes with blast-radius limits and rollback; approval bound to exact action/arguments/target with short expiry; immutable audit; kill switch; tier promotion on approved-success evidence, demotion on recurrence.

**4. What breaks when the catalogue is wrong?**
Blast radius undercomputed, owners misrouted, fallback paths missed. Mitigations: drift detection, traversal caps, approval for high-tier targets, and hygiene tasks generated from every investigation that finds an error.

**5. When does act-and-report become acceptable?**
Reversible action, bounded blast radius within tier limit, repeated approved successes, zero recurrences, rehearsed rollback and audit — per action class, never globally.

## Mastery check

- Specify catalogue provenance, refresh, drift detection and stale-labelled read paths.
- Bound blast-radius traversal by depth, tier and fan-out.
- Design the remediation registry: tiers, approval binding, rollback, audit, kill switch.
- Define promotion/demotion arithmetic per action class.

## Sources

- Meesho engineering blog (primary): Khoj.AI catalogue dependency graph refreshed nightly, tiered approval-gated remediation — https://www.meesho.io/blog/from-hypothesis-to-answer-how-we-took-khoj-ai-to-80-accuracy
- Khushal Kumar, seed explainer post on Khoj.AI — https://lnkd.in/p/dtut_Run
- Mona Ranadive (Datadog Bits), hypothesis-tree investigation and autonomous operations (vendor-reported) — https://www.linkedin.com/posts/mona-r_excited-to-launch-bits-autonomous-operations-activity-7533959129212571649-1ssA
- Sean Bell (Resolve AI), SRE-1 RL-trained incident model, cited causal chains (vendor benchmark) — https://www.linkedin.com/posts/seanbell3_we-made-a-thing-sre-1-is-an-ai-agent-activity-7528876639204671489-46lZ
- Creator posts above are starting points, not authority: re-verify fast-changing vendor, protocol and pricing claims against primary documentation, and treat reported numbers as author claims until replicated.

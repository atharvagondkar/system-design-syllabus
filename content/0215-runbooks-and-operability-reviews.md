---
title: Runbooks and operability reviews
group: 10 · Reliability & SRE
order: 215
---
# Runbooks and operability reviews

## Definition

Runbooks are documented, tested procedures for responding to known operational situations — alerts, failovers, saturation, certificate expiry — specifying diagnosis steps, mitigation actions, escalation paths, and verification. Operability reviews are design-time assessments that a system can be monitored, deployed, rolled back, scaled, and debugged by the team that will own it at 3 a.m. Together they encode operational knowledge outside individual heads, converting incidents from improvisation into execution and preventing un-operable designs from reaching production in the first place.

## Intuition

A runbook is a checklist written by your calm, rested self for your future, paged, half-awake self. Aviation learned this a century ago: expertise does not survive fatigue and stress, but checklists do. The operability review is the same idea moved earlier — asking before launch whether anyone can tell the system is broken, stop it safely, and undo the last change, because discovering the answer during the first incident is the expensive way to learn.

## Diagram

```
[Alert] --> [Runbook: diagnose -> mitigate -> escalate] --> [Resolved]
[Design review] --> [Operability gate: dashboards, alerts, rollback]
```

## How it works / Formal theory

A useful runbook is linked from the alert itself and structured as: what this alert means in user impact, how to confirm it is real, likely causes ranked, exact mitigation commands or console steps, how to verify recovery, and when and to whom to escalate. Commands are copy-pasteable with placeholders clearly marked; dangerous steps carry warnings and preconditions. Runbooks are versioned with the code they operate, reviewed after every incident that used or should have used them, and tested in game days — an untested runbook is a hypothesis with formatting.

```
alert → runbook link → confirm → mitigate → verify → escalate/close
runbook quality = tested in game day + updated after incident + owner named
automation gradient: document → script → self-healing with guardrails
```

Operability reviews gate launches with concrete questions: SLIs and dashboards defined, alerts tied to user impact with runbooks, rollback tested, capacity and load limits known, dependencies tiered with fallbacks, data backup and restore rehearsed, feature flags for risky paths, on-call rotation staffed and trained. The review's power is timing — adding observability or a kill switch is cheap before launch and painful after.

The maturity path automates runbook steps that recur: a procedure executed monthly by hand should become a script, then a self-healing action with audit logging and blast-radius limits, leaving humans the judgement calls. Metrics: percentage of pages with runbooks, runbook usage and success in incidents, repeat manual toil hours, and review findings closed before launch.

## Worked example

Hypothetical: an alert fires at 03:12 — 'queue oldest-message age > 15 min' — linking a runbook that says: check consumer error rate and downstream database saturation first; if database-bound, do not scale consumers (it worsens saturation), instead shed the low-priority lane with a named flag; verify age falling within 10 minutes; escalate to the database owner if saturation persists. The on-call engineer, new to the team, executes it in 12 minutes. Without the runbook, the intuitive move — scale consumers — would have deepened the outage. The runbook encoded a counterintuitive lesson from a previous incident, which is exactly its job.

Runbook coverage should be measured against pages actually received: every alert that pages a human either links a tested runbook or is a candidate for deletion, demotion to a ticket, or automation. Operability reviews likewise need teeth and memory — findings tracked to closure, repeat findings escalated, and launch exceptions signed by someone accountable for the risk. The cultural signal matters as much as the artefacts: teams that reward operability work in promotion and planning get systems that are operable.

## Comparisons & trade-offs

| Option | Strengths | Costs / when it loses |
|---|---|---|
| Runbooks linked from alerts | Calm-self knowledge at 3 a.m.; consistent response; trainable | Stale runbooks mislead; needs ownership and testing |
| Operability review gates | Un-operable designs caught pre-launch, cheap to fix | Can become checkbox theatre without teeth and follow-up |
| Automated remediation | Seconds-fast, tireless, auditable | Wrong automation acts at machine speed; needs guardrails |
| Tribal knowledge only | Zero documentation overhead | Bus factor, fatigue errors, inconsistent response, burnout |

## Failure modes & traps

- Runbooks written once and never tested or updated, confidently directing responders to retired dashboards and dead commands.
- Alerts with no runbook link, forcing responders to search wikis while users wait.
- Runbook steps that are vague ('check the database') instead of exact commands, thresholds, and decision branches.
- Operability reviews as rubber stamps, launching without rollback, dashboards, or staffed on-call.
- Automating remediation without blast-radius limits or audit logs, so a buggy self-heal becomes an outage source.
- No owner per runbook, so updates after incidents are everyone's job and therefore nobody's.

## Interview follow-ups

**Q1. What belongs in a runbook?** User impact, confirmation steps, ranked causes, exact mitigation commands, verification, escalation — linked from the alert and versioned with the code.

**Q2. How do runbooks stay true?** Tested in game days, updated after every relevant incident, owned by name, and pruned when systems retire.

**Q3. What does an operability review gate?** SLIs/dashboards, alert quality, rollback, capacity limits, dependency fallbacks, restore rehearsal, flags, and staffed on-call — before launch.

**Q4. When should a runbook become automation?** When it recurs and steps are deterministic; add guardrails, audit logs, and a kill switch, keeping humans for judgement.

## Cheat sheet

- Alert → runbook → confirm → mitigate → verify → escalate.
- Exact commands and thresholds, not vague advice; version with code.
- Test runbooks in game days; update after every incident; name an owner.
- Operability review: dashboards, rollback, capacity, fallbacks, restore, on-call.
- Automate recurring deterministic steps with guardrails and audit.

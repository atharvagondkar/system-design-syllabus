---
title: Incident response and postmortem-driven design
group: 10 · Reliability & SRE
order: 203
---
# Incident response and postmortem-driven design

## Definition

Incident response is the organised process for detecting, mitigating, and resolving production failures: declaring severity, assigning roles (incident commander, communications lead, responders), mitigating before root-causing, and communicating status to users and stakeholders. Postmortem-driven design closes the loop: blameless postmortems analyse contributing factors and convert them into engineering changes — guardrails, automation, architecture fixes — with owners and deadlines. Together they treat incidents as tuition: the organisation pays in downtime, and the only way to get value is systematic learning that makes the same failure impossible or harmless.

## Intuition

During an incident, the scarcest resource is coordinated attention, not cleverness. Structure — one commander, one comms channel, a running timeline — stops ten engineers from debugging the same log line while nobody tells users anything. Afterwards, blame is the enemy of information: if people fear punishment, timelines get sanitised and the real contributing factors stay hidden until they cause the next outage. Blameless does not mean accountability-free; it means fixing systems and incentives rather than naming culprits.

## Diagram

```
[Alert] --> [Incident commander + responders] --> [Mitigate first]
                    |                                   |
                    v                                   v
              [Comms/status]              [Postmortem -> action items]
```

## How it works / Formal theory

Detection comes from SLO burn alerts, synthetic checks, and user reports; declaration thresholds by severity (SEV1: core journey down; SEV2: major degradation) trigger paging and roles. Mitigation precedes diagnosis: roll back the deploy, shed load, fail over, disable the flag — restore service first, understand later, because users do not care which line of code did it. The commander coordinates and decides, responders investigate in parallel threads, comms updates status pages on a cadence (e.g. every 30 minutes) with what is known, impact, and next update time.

```
MTTD = detect − start;  MTTM = mitigate − detect;  MTTR = resolve − start
severity by user impact: journeys affected × fraction of users × duration
postmortem actions: owner + deadline + verification method, tracked to closure
```

Postmortems reconstruct the timeline from logs, deploys, and chat; identify contributing factors across technology, process, and organisation (a missing alert, a risky default, an understaffed rotation); and ask why the system allowed the error, not who made it. Action items favour systemic fixes — automated rollback, config validation, blast-radius limits — over 'be more careful' and training reminders, which decay. Review forums share lessons across teams, and recurring incident themes feed reliability roadmaps and error-budget policy.

Design feedback is the point: incidents reveal which dependencies are critical, which fallbacks were fiction, and where observability was blind. Mature organisations measure repeat-incident rate and action-item closure, not just MTTR, because fast recovery from the same failure every month is still failure.

## Worked example

Hypothetical: at 14:02 a config push sets a cache TTL to zero, stampeding the database; burn-rate alerts page at 14:05. The commander declares SEV1, comms posts 'checkout degraded' by 14:10, and responders roll back the config at 14:18 without yet knowing why TTL zero was accepted. Service recovers by 14:25 — MTTM about 20 minutes. The postmortem finds no validation bounds on TTL, no canary for config pushes, and a dashboard that hid database saturation. Actions: schema validation rejecting TTL < 5 s, config canaries at 1% for 10 minutes, saturation alerts — each owned and dated. The next bad config is rejected by tooling, which is postmortem-driven design working as intended.

Severity classification deserves pre-agreement with worked examples, because debating whether an outage is SEV1 or SEV2 during the outage wastes the scarcest minutes. Customer-impact estimation — journeys affected, fraction of users, revenue at risk — should be a responder role with dashboards prepared in advance, feeding both comms and executive escalation. After resolution, a short incident review within days, while memory is fresh, beats a polished document a month later; the timeline assembled during the incident, not reconstructed afterwards, is the reliable record.

## Comparisons & trade-offs

| Option | Strengths | Costs / when it loses |
|---|---|---|
| Hero-driven response | Fast when the right person is awake; zero process overhead | Bus factor, burnout, no comms discipline, lessons stay in one head |
| Structured IC model | Parallel work, clear decisions, reliable user communication | Ceremony cost for small incidents; needs training and practice |
| Blame-focused postmortem | Feels accountable; satisfies anger | Timelines sanitised, factors hidden, failures repeat |
| Blameless + systemic actions | Honest timelines, fixes that remove failure classes | Requires leadership discipline; actions must actually be tracked |

## Failure modes & traps

- Root-causing before mitigating, extending user impact while engineers satisfy curiosity about the trigger.
- No single commander, so responders duplicate work, contradict each other in channels, and nobody owns the mitigation decision.
- Silent status page during a visible outage, flooding support and social channels with users asking what the team already knows.
- Postmortem action items like 'add monitoring' or 'be careful' with no owner, deadline, or verification, guaranteeing recurrence.
- Blame in the review, teaching everyone to hide the next timeline's inconvenient facts.
- Measuring only MTTR, rewarding fast recovery while the same incident recurs monthly.

## Interview follow-ups

**Q1. Mitigate or root-cause first?** Mitigate: rollback, failover, shed, disable. Diagnosis proceeds in parallel or after, because user impact is the metric that matters during the incident.

**Q2. What does blameless actually mean?** Assume people acted reasonably given their information and tools; fix the system that made the error possible or harmful, while keeping ownership of follow-up actions.

**Q3. What makes a postmortem action item good?** Systemic, owned, dated, and verifiable — validation, automation, or architecture change rather than reminders to be careful.

**Q4. Which metrics show the system improving?** Repeat-incident rate, action-item closure time, MTTD/MTTM trends, and error-budget consumption by cause.

## Cheat sheet

- Roles: incident commander, comms lead, responders; one timeline, one channel.
- Mitigate before root-causing; rollback/failover/shed first.
- Status cadence: impact, what is known, next update time.
- Blameless postmortem → systemic actions with owner + deadline + verification.
- Track repeat incidents and action closure, not MTTR alone.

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

## Deep dive — derivations, edge cases and decision rules

Incident metrics decompose total user harm into phases, and each phase has a different lever. Harm is roughly the integral of impact over time: affected request rate times error fraction integrated from start to resolution. Detection delay $MTTD$ is bought down with burn-rate alerts and synthetics; mitigation delay is bought down with rollback automation, feature flags, and pre-authorised actions; full resolution, including data repair and backfill, may lag far behind mitigation and should be tracked separately so a fast mitigation is not mistaken for complete recovery. Severity can be derived rather than debated: score equals fraction of users affected times journey criticality times expected duration, mapped to thresholds agreed in advance. Postmortem action quality has its own hierarchy — eliminating the failure class beats detecting it faster, which beats a runbook, which beats a reminder — because each level relies less on human vigilance. Repeat-incident rate is the honest outcome metric: if the same contributing factor recurs, the loop is not closing regardless of how polished documents look.

$$
harm \approx \int \lambda(t)\, e(t)\, dt, \qquad
MTTR = MTTD + MTTM + repair, \qquad
severity \propto users \times criticality \times duration
$$

Queueing of attention also matters: with one commander and $k$ parallel investigation threads, coordination cost grows with thread count, so adding responders past a point slows mitigation. Communication cadence is a control problem too — updates at fixed intervals with next-update promises reduce inbound questions that otherwise consume responder attention. Error-budget accounting closes the loop financially: incidents that burn large budget fractions should trigger reliability investment proportional to the burn, making prioritisation arithmetic rather than advocacy.

**Second hypothetical example.** Hypothetical: a login service handling 1,200 requests/s suffers a bad deploy causing 30% failures. Detection takes 6 minutes, mitigation by rollback a further 9 minutes, so user-facing harm is about $1200 \times 0.3 \times 900 \approx 324{,}000$ failed logins. Sensitivity: halving detection to 3 minutes through a faster burn alert saves about $1200 \times 0.3 \times 180 = 64{,}800$ failures; halving mitigation instead, via automated rollback, saves the same arithmetic amount but also helps every future incident whose detection is already fast. If failure fraction were 100% rather than 30%, harm more than triples to about 1.08 million, and severity classification should jump accordingly even though duration is unchanged. If the same incident occurred at 04:00 with traffic at 150/s, harm falls eightfold, which is why event-based severity beats clock-based intuition.

Additional edge cases: incidents caused by a vendor, where mitigation is limited to fallbacks and communication, and the postmortem must still produce internal actions; security incidents, where evidence preservation conflicts with fast rollback; slow-burn data corruption discovered weeks later, where the timeline starts before detection by design; and incidents during incidents, when a second failure steals the commander. Blamelessness has limits too: repeated disregard of agreed safeguards is a management issue, and treating it as pure system design erodes standards. Action items can also create risk — an automated rollback triggered by a faulty metric becomes its own outage source, so guardrails need their own testing and kill switches.

Decision rules: if mitigation is known and reversible, then execute it before diagnosis, because harm integrates over every minute of debate. If severity thresholds are met, then declare and assign roles immediately, because coordination overhead is cheaper than duplicated work. If a postmortem action is a reminder or training, then push for a systemic fix instead, because vigilance decays. If the same factor appears in two postmortems, then escalate to roadmap-level investment, because the loop has demonstrably not closed. If an incident burns a large budget share, then freeze risky launches until actions land, because the budget policy must bite to mean anything.

### Sources

- [Google SRE Book: managing incidents](https://sre.google/sre-book/managing-incidents/)
- [Google SRE Book: postmortem culture](https://sre.google/sre-book/postmortem-culture/)

## Cheat sheet

- Roles: incident commander, comms lead, responders; one timeline, one channel.
- Mitigate before root-causing; rollback/failover/shed first.
- Status cadence: impact, what is known, next update time.
- Blameless postmortem → systemic actions with owner + deadline + verification.
- Track repeat incidents and action closure, not MTTR alone.

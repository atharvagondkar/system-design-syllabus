---
title: 'Alert-storm collapsing and agent availability: one incident, one investigation, even when the platform is down'
group: 17 · Latest AI systems design
order: 510
---
# Alert-storm collapsing and agent availability: one incident, one investigation, even when the platform is down

> 17.4 Incident / RCA agent systems

## Definition

Alert-storm collapsing is the subsystem that turns hundreds of simultaneous alerts from one underlying incident into a single investigation with a single owner, instead of hundreds of duplicate pages and agent runs. Khoj.AI collapses alert storms so one incident does not spawn many investigations; vendor and in-house posts in this sweep report the same need from every angle — alert grouping by service, labels, routing and ownership, alarm auto-correlation rates around 70% in a telecom NOC deployment (author-reported), burn-rate triggering before SLO breach. The second half of the design is agent availability: the incident agent is downstream of the systems it investigates, so it must keep working — degraded, honest, bounded — when telemetry backends are slow, the catalogue is stale, a cloud zone is impaired, or the alert pipeline itself is the thing on fire. An agent that investigates every duplicate perfectly still fails operationally; an agent that dies with the platform fails exactly when it is needed.

> Evidence note: built from the Meesho Khoj.AI engineering blog (primary source) plus public LinkedIn posts paraphrased 2026-12-29. Accuracy, MTTR and hours-saved figures are author/vendor-reported and are **not comparable** across systems — ground truth, alert mix, lab vs production, and diagnosis vs remediation all differ. Worked examples are hypothetical unless a source is named.

## Intuition

Incidents are correlated by nature. One bad deploy breaks a dependency, forty services alert on symptoms, retries amplify load, and the paging system delivers the same incident forty times with forty different service names. Humans collapse this instinctively — one war room, one incident commander — but naive automation multiplies it: forty investigations, forty hypotheses, forty Slack threads, and a telemetry backend hammered by forty agents querying the same windows during an outage. Collapsing is therefore a load-shedding and attention-protection system before it is an AI feature. Grouping keys (service, labels, topology, time proximity, shared dependency, shared recent change) decide what is one incident; inhibition rules suppress downstream symptom alerts once a parent cause is under investigation; and the investigation itself becomes a singleton per incident with joiners attaching evidence instead of spawning rivals. Availability design mirrors the same realism: the agent's dependencies — telemetry, catalogue, model provider, chat platform — each need a degraded mode that still produces value (change timeline from cache, abstention with evidence gaps stated, queue-and-resume) rather than silence or confident invention.

## How it works / Formal framework

- **Collapse before investigating.** Stream-process alerts into incident candidates using grouping keys: topology-aware dependency overlap, shared recent change, label/routing/ownership similarity, time-window proximity. One investigation per incident; later alerts join as evidence with their viewpoint attached.
- **Inhibit downstream symptoms.** Once a parent incident is under investigation, suppress or fold symptom alerts from known dependents, while keeping a counter and sample so suppression itself is observable. Inhibition expires; a symptom that outlives the parent reopens as its own incident.
- **Bound investigation concurrency and cost.** Per-incident singleton with idempotency keys, global concurrency caps, severity-tiered depth, backpressure queues with explicit drop/defer policy for low-severity storms. The agent must never become a retry amplifier against sick telemetry backends.
- **Design degraded modes per dependency.** Telemetry down: investigate from change timeline, catalogue cache and memory, state evidence gaps, abstain where decisive data is missing. Model provider down: queue with checkpointed state, deterministic checks still run. Chat down: write to ticket/status page. Catalogue stale: label staleness in every verdict.
- **Keep the agent off the failing path.** Agent infrastructure in a separate failure domain from the platform it watches where feasible, read-only credentials scoped per tool, and a kill switch that stops investigations without stopping alerting. The agent is an advisor to incident response, never a dependency of it.

The quantitative spine of the decision is:

$$\text{investigations}=\text{incidents after collapsing}\ll\text{alerts}\qquad\text{load on telemetry}\le\text{concurrency cap}\times\text{per-investigation budget}$$

The two inequalities are the design contract: investigation count tracks incidents, not alerts, and worst-case telemetry load is a chosen cap, not a function of storm size. If either scales with alert volume, the storm wins.

## Diagram

```text
Alert stream (storm: hundreds of symptoms)
        |
        v
Grouping + inhibition: one incident candidate
        |
        v
Singleton investigation, joiners attach evidence
        |
        v
Bounded concurrency, severity-tiered depth
        |
        v
Verdict in alert thread; degraded modes stated
```

## Worked example

Hypothetical worked example (illustrative numbers only). At 02:14 a bad config change saturates a shared connection pool. Within three minutes, 412 alerts fire across 38 services. Without collapsing, the agent starts 412 investigations, telemetry query load rises 30-fold against backends already struggling, on-call receives dozens of threads, and the first correct hypothesis is buried under duplicates. With collapsing: grouping by shared dependency and the common recent change folds 412 alerts into one incident candidate within 40 seconds, inhibition suppresses downstream symptom pages while counting them, and a single investigation runs change-first, finding the pool config change and reconciling caller/proxy/callee evidence. Severity tiering gives this Sev1 deep mode while a simultaneous low-severity storm elsewhere queues. Mid-incident the metrics backend degrades; the agent continues from cached change timeline and catalogue, marks two evidence gaps in its update, and abstains on a secondary hypothesis instead of inventing one. Total agent telemetry load stays under its cap. The post-incident review measures collapse ratio (412:1), time-to-single-incident, suppressed-alert accounting and degraded-mode honesty — the metrics of this subsystem, distinct from RCA accuracy.

## Comparisons & trade-offs

| Approach | Strength | Weakness | When it wins |
|---|---|---|---|
| Topology + change-aware collapsing | One incident per cause; joiners add evidence | Needs catalogue accuracy; grouping errors merge distinct incidents | Microservices platforms with catalogue |
| Label/time-window grouping only | Simple, no catalogue dependency | Merges coincidences, splits true incidents | Small estates, first iteration |
| Investigate every alert, dedupe verdicts | No grouping logic upfront | Storm load on telemetry and humans; buried signal | Never at storm scale |
| Human-only collapsing (war room) | Judgement-rich | Slow at 2 AM; does not scale with alert volume | Complement: agent proposes, commander confirms |

Over-merging hides a second incident; under-merging recreates the storm. Merge aggressively for investigation, but keep suppressed alerts counted, sampled and able to reopen.

## Failure modes & traps

- Agent load scaling with alert volume, turning the investigator into a denial-of-service against sick telemetry backends.
- Inhibition without accounting: suppressed alerts uncounted and unrecoverable, hiding the second incident.
- Grouping on time proximity alone during a busy deploy window, merging unrelated incidents that share a clock.
- Degraded mode that silently lowers evidence quality while keeping confident language; gaps must be stated in the verdict.
- Agent hosted inside the failure domain it watches, dying with the platform at the moment of maximum need.

## Interview follow-ups

**1. One incident fires 500 alerts across 40 services at 2 AM. First five minutes?**
Collapse by topology/change/labels into one incident, inhibit downstream symptoms with accounting, start a singleton change-first investigation, route to owners, post in the alert thread — and deliberately not investigate duplicates or page forty teams.

**2. How do you avoid merging two independent incidents?**
Require shared dependency or shared change, not time alone; keep joiner evidence visible; suppressed alerts can reopen on divergence or parent resolution; measure over-merge rate in reviews.

**3. Telemetry backend is down with the platform. What does the agent do?**
Degraded mode: cached change timeline, catalogue and memory investigation, explicit evidence gaps, abstention on decisive missing signals, checkpointed queue for when backends recover.

**4. How do you bound cost during a storm?**
Concurrency caps, per-investigation budgets, severity-tiered depth, backpressure with stated drop/defer policy — load is a chosen cap, not storm-sized.

**5. Where does the agent run, and what can it touch?**
Separate failure domain where feasible, read-only scoped credentials, kill switch independent of alerting; incident response must never depend on the agent being up.

## Mastery check

- Design grouping keys and inhibition with suppressed-alert accounting and reopen rules.
- Bound investigation concurrency and telemetry load independent of storm size.
- Specify degraded modes per dependency with honest evidence-gap reporting.
- Measure collapse ratio, over/under-merge rates and time-to-single-incident.

## Sources

- Meesho engineering blog (primary): Khoj.AI alert-storm collapsing and tiered remediation — https://www.meesho.io/blog/from-hypothesis-to-answer-how-we-took-khoj-ai-to-80-accuracy
- Khushal Kumar, seed explainer post on Khoj.AI — https://lnkd.in/p/dtut_Run
- Jagadish Pradhan, telecom NOC copilot: alarm auto-correlation and human-approved actions (author-reported) — https://www.linkedin.com/posts/jagadish-pradhan-88301323_forwarddeployedengineer-devsecops-agenticai-activity-7535746660770074624-sig5
- SK Santhosh J, bounded first-level incident analysis with abstention and clarification — https://www.linkedin.com/posts/sk-santhosh-j_ai-sre-aiops-activity-7504169247460184064-Ssq0
- Creator posts above are starting points, not authority: re-verify fast-changing vendor, protocol and pricing claims against primary documentation, and treat reported numbers as author claims until replicated.

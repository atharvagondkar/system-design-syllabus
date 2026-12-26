---
title: Cost and operability as design constraints
group: 1 · Interview method & communication
order: 16
---
# Cost and operability as design constraints

> 1.3 Architecture narration & deep dives · Priority P1

## Definition

Cost is the infrastructure spend per unit of work — per 1,000 requests, per DAU per month, per GB stored or egressed. Operability is the human cost of running the system: number of moving parts, failure modes, upgrade and backfill procedures, on-call burden, and how safely a tired engineer can change it at 3 a.m. Both are design constraints with the same status as latency: a correct design that bankrupts the product or cannot be operated is a failed design.

## Intuition

At small scale, engineering time dominates and managed services win. At large scale, unit economics dominate: egress fees, storage replication and idle headroom become line items that decide viability. Interviewers raise cost to test whether candidates design for the business or for the diagram — and operability to test whether the design survives contact with deploys, migrations and incidents.

## Diagram

```text
Design option
   |        |           |              |
   v        v           v              v
 Compute  Storage    Egress      Ops burden
 $/1k req $/GB-mo    $/GB out    on-call, deploys, backups
   |        |           |              |
   +--------+-----+-----+--------------+
                  v
      Total cost per unit of work vs budget ceiling
```

## How it works / Formal theory

Build a rough unit-cost model from the estimation numbers:

```text
monthly cost = compute (instances x $/hr x 730)
             + storage (GB x $/GB-month x replication)
             + egress (GB out x $/GB)          <- often the surprise
             + requests/ops fees (managed services, CDN)
             + redundancy headroom (multi-AZ/region multiplier)
unit cost    = monthly cost / (DAU x 30)   or per 1,000 requests
```

Order-of-magnitude anchors (hypothetical, vary by provider): object storage ~$0.02/GB-month, egress to internet ~$0.05–0.09/GB, a mid-size VM ~$50–200/month, CDN egress cheaper than origin egress. The exact prices matter less than identifying the dominant term: for media, egress; for data-heavy analytics, storage+scan; for request-heavy APIs, compute.

Operability checklist per component added:

```text
- Who owns it? What pages at night, and what is the runbook?
- How are schema changes, backfills and rebalancing done online?
- What is the blast radius of a bad config/deploy? Canary? Rollback?
- Observability: metrics, logs, traces, per-tenant breakdown?
- Build vs buy: managed service premium vs staffing a datastore team
```

Complexity budget: each new stateful system (queue, cache, search index, second database) adds failure modes and upgrade work. Prefer boring, well-understood components; spend novelty only at the crux.

## Worked example (hypothetical)

Hypothetical video service: 10M DAU, each watches 20 minutes/day at 2 Mbps average bitrate.

```text
egress/user/day = 20 min x 60 s x 2 Mbps / 8 = 300 MB/day
total egress    = 10M x 300 MB = 3 PB/day = 90 PB/month
at $0.05/GB     = 90M GB x $0.05 = $4.5M/month egress alone
via CDN at $0.02/GB effective (hypothetical negotiated) = $1.8M/month
```

Design consequences stated aloud: CDN with high hit ratio is a cost feature, not just latency; adaptive bitrate caps and efficient codecs (30–50% bitrate saving) beat server optimisation; storing multiple renditions trades cheap storage (~$0.02/GB-month) against expensive egress. Operability: transcoding fleet is stateless and autoscaled (easy), catalogue DB is small (easy), the hard operational surface is CDN cache invalidation and origin shielding during viral spikes.

Contrast a hypothetical internal tool at 500 users: the same architecture would be absurd; one managed database and a monolith minimise the dominant cost — engineer time.

## Comparisons & trade-offs

| Choice | Cost effect | Operability effect |
|---|---|---|
| Managed DB/queue | Premium per unit | Far less on-call, upgrades handled |
| Self-hosted at scale | Cheaper per unit | Dedicated team, incident ownership |
| Multi-region active-active | ~2x+ infra | Conflict handling, complex failover |
| Extra cache tier | Saves DB/egress cost | Invalidation bugs, another failure mode |
| Microservices split | More instances, network | Independent deploys; distributed debugging |

## Failure modes & traps

- **Egress blindness**: designing media delivery without pricing bytes out.
- **Idle headroom everywhere**: 3x over-provisioning in every tier compounds to an unaffordable bill; autoscale and right-size.
- **Resume-driven components**: adding Kafka, service mesh and three databases for 100 QPS.
- **No migration story**: schema change or backfill requiring downtime the NFRs forbid.
- **Observability as afterthought**: no per-endpoint latency/error metrics means incidents are undiagnosable.

## Interview follow-ups

**Q: How do you estimate cost quickly?**
A: Dominant term first: egress GB, storage GB-months, instance count from QPS; multiply by anchor prices, state assumptions.

**Q: Build vs buy for a queue?**
A: Buy/managed until scale or special requirements (ordering, retention) justify operating one; operating stateful infra is a staffing decision.

**Q: Cost must halve — levers?**
A: Cache hit ratio up, colder storage tiers, smaller instances/autoscaling, codec/bitrate, reserved capacity, drop multi-region to multi-AZ.

**Q: What makes a system operable?**
A: Few stateful parts, automated failover/rollback, dashboards per SLO, runbooks, safe backfill tooling, boring technology.

**Q: When is over-engineering justified?**
A: When the crux demands it or growth makes retrofit far costlier than building now — with numbers.

## Deeper mechanics

FinOps habits translate cost awareness into routine practice: tag resources by service and team so unit costs are attributable, alert on cost anomalies the way you alert on errors, and review the largest line items monthly because architectures drift. Reserved or committed-use discounts can cut compute cost 30–60% for steady baseload, while spot/preemptible capacity suits stateless and batch work that tolerates interruption. Data-transfer pricing deserves special suspicion: cross-AZ and cross-region traffic fees quietly punish chatty architectures, which is another argument for co-locating tightly coupled services and caching aggressively at edges. Operability has an analogous routine: error budgets governing release pace, blameless postmortems converting incidents into design changes, and toil measurement so manual work gets automated before it consumes the team. In an interview, one sentence connecting these — "we would track cost per thousand requests and error budget together, since both are budgets the design spends" — signals production maturity economically and operationally at once.

## Cheat sheet

- Unit cost = monthly spend ÷ DAU-months or per 1,000 requests.
- Find the dominant term: egress, storage, or compute; optimise that.
- Anchors: storage ~$0.02/GB-mo, egress ~$0.05–0.09/GB (hypothetical).
- Each stateful component adds on-call surface; spend complexity at the crux.
- Managed services trade money for engineer time — often correctly.

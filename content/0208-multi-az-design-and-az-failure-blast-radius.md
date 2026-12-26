---
title: Multi-AZ design and AZ failure blast radius
group: 10 · Reliability & SRE
order: 208
---
# Multi-AZ design and AZ failure blast radius

## Definition

Multi-AZ design spreads a system across availability zones — physically separate facilities within a cloud region, with independent power and networking but low-latency links — so the loss of one zone does not cause an outage. AZ failure blast radius analysis asks what actually breaks when a zone disappears: instances, database replicas, queues, and the capacity and quorum consequences for survivors. It is the standard first tier of redundancy because synchronous replication and consensus are feasible at intra-region latencies, unlike cross-region where physics forces asynchronous trade-offs.

## Intuition

An AZ is a building that can burn, flood, or lose power without taking its neighbours with it — mostly. The design work is verifying that 'mostly': shared control planes, regional services, and your own single points (one NAT gateway, one database primary, one config store) quietly re-couple zones. Multi-AZ on a diagram is easy; the blast-radius question — simulate the zone vanishing at peak and enumerate what users see — is where honesty enters.

## Diagram

```
        [Load balancer]
       /       |        \
   [AZ-a]    [AZ-b]    [AZ-c]    each <=67% peak: lose one, survivors cope
```

## How it works / Formal theory

Stateless tiers run instances in at least two, preferably three AZs behind a load balancer with health checks; capacity policy ensures survivors absorb peak load (three AZs ⇒ run ≤67% at peak). Data tiers use synchronous replication or quorum consensus across zones: managed databases with multi-AZ standby, Raft/Paxos systems with one voter per AZ, quorum reads/writes (R+W>N) so one zone's loss leaves a majority. Queue and stream systems replicate partitions across AZs with in-sync replica requirements.

```
3 AZs, survive 1: provisioned ≥ peak × 3/2; normal peak utilisation ≤ 67%
quorum: majority of voters must survive ⇒ odd counts, one per AZ
cross-AZ latency ~0.5–2 ms: sync replication viable; cross-region 30–150 ms: usually not
```

Blast-radius analysis enumerates hidden couplings: regional control-plane APIs needed to scale or fail over during the event, single-AZ NAT or egress paths, DNS, certificate and secret stores, deployment pipelines, and dependencies that are themselves single-AZ. Data-transfer costs between AZs also shape design — chatty cross-AZ traffic is billed and adds latency, favouring zone-aware routing that keeps requests within a zone when possible while preserving failover.

Failure behaviour needs rehearsal: AZ evacuation drills, game days draining a zone, and verifying autoscaling replaces capacity in surviving zones without hitting quotas. Partial AZ failures — degraded networking, elevated latency rather than clean loss — are nastier than total loss because health checks flap and retries amplify; latency-based outlier ejection helps.

## Worked example

Hypothetical: a service runs 90 instances across three AZs at 60% peak utilisation, database primary in AZ-a with synchronous standby in AZ-b, cache clusters replicated per zone. AZ-a fails at peak: 60 instances remain facing peak load, utilisation jumps to 90% — hot but serving; the database promotes the AZ-b standby in ~60 seconds with zero committed-data loss due to synchronous replication; autoscaling adds instances in AZ-b/c over the next five minutes. Contrast the same diagram with instances only in two AZs at 85% utilisation: losing one leaves 170% load on survivors and a cascade. The topology label 'multi-AZ' is identical; the capacity maths decides the outcome.

Zone-aware routing can reduce cross-AZ traffic cost and latency by preferring same-zone endpoints for service calls, provided failover to other zones is automatic and tested; the saving is real at scale, but a routing preference that becomes a hard pin recreates single-AZ risk. Data services need the same scrutiny: a queue or cache tier whose replicas cluster in one zone, or whose leader election spans zones unevenly, quietly narrows the blast-radius protection the compute tier achieved. Audit placement, not intentions.

## Comparisons & trade-offs

| Option | Strengths | Costs / when it loses |
|---|---|---|
| 2 AZs active-active | Simpler; survives zone loss with 2× headroom | ≤50% peak utilisation for full absorption; quorum awkward |
| 3 AZs active-active | Quorum-friendly; ≤67% utilisation absorbs one loss | More cross-AZ traffic and cost; partial failures more complex |
| Multi-AZ standby (DB) | Sync replication, automatic promotion, no data loss | Standby idle cost; promotion still a brief write outage |
| Single AZ + backups | Cheapest; simplest operations | Zone event = extended outage; restore time measured in hours |

## Failure modes & traps

- Instances spread across AZs but a single database primary, NAT gateway, or config service coupling them back together.
- Peak utilisation above the absorption threshold, so AZ loss cascades into survivors instead of degrading gracefully.
- Quorum systems with voters unevenly placed (two of three in one AZ), losing majority when that zone fails.
- Depending on the regional control plane to scale or fail over during an event that impairs that same control plane.
- Cross-AZ chattiness ignored until the data-transfer bill and added latency arrive together.
- Never rehearsing AZ evacuation, discovering quota limits or missing capacity in surviving zones during the real event.

## Interview follow-ups

**Q1. Why three AZs rather than two?** Quorum majority survives one loss, and absorption headroom is 1.5× rather than 2× provisioned capacity.

**Q2. What still couples AZs together?** Regional control planes, shared dependencies, single egress/NAT, DNS, secrets/config stores, and your own deployment pipeline.

**Q3. Sync or async replication within a region?** Sync is viable at ~1 ms cross-AZ latency and gives zero-loss promotion; the cost is write latency coupled to the slowest replica.

**Q4. How do you verify blast radius?** Game-day AZ drains at realistic load, checking capacity absorption, promotion, quota headroom, and user-visible SLIs.

## Cheat sheet

- 3 AZs survive 1 loss at peak ⇒ run ≤67% peak utilisation.
- One quorum voter per AZ; majority must survive the loss.
- Cross-AZ ~0.5–2 ms enables sync replication; cross-region usually cannot.
- Audit hidden couplings: NAT, control plane, config/secrets, pipelines.
- Rehearse AZ evacuation; partial degradation is nastier than clean loss.

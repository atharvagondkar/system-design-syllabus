---
title: Failover mechanics: detection, promotion, fencing
group: 10 · Reliability & SRE
order: 199
---
# Failover mechanics: detection, promotion, fencing

## Definition

Failover is the controlled transfer of a primary role — database writer, leader, region endpoint — to a standby after failure or planned maintenance. Its mechanics separate into detection (deciding the primary is truly gone), promotion (making a standby authoritative), and fencing (ensuring the old primary cannot continue acting). Most failover disasters come not from slow promotion but from ambiguous detection and absent fencing, where two primaries accept writes simultaneously and the system must later reconcile divergent histories, a far worse outcome than brief unavailability.

## Intuition

Declaring a leader dead is a judgement call under uncertainty: a silent primary may be crashed, partitioned, or merely slow, and each guess has a price. Promote too eagerly and you get split-brain; wait too long and downtime stretches. Fencing is the seatbelt for the eager case — even if the old primary wakes up believing it still leads, revoked credentials, storage locks, or epoch checks stop it from doing damage. Good failover design assumes detection will sometimes be wrong and makes being wrong survivable.

## Diagram

```
[Primary] --heartbeat--> [Detector / quorum] --promote--> [Standby]
    ^                            | fence old primary first
    +---- clients reconnect -----+  (prevent split-brain writes)
```

## How it works / Formal theory

Detection uses heartbeats with timeouts, health checks from multiple vantage points, and quorum: a majority of witnesses agreeing the primary is unreachable is stronger evidence than one observer's silence. Timeout choice trades false positives against RTO; failure detectors in practice use phi-accrual or adaptive thresholds rather than fixed counts. Leases bound leadership in time: a primary must renew its lease to keep writing, so a partitioned primary's authority expires on its own even if nobody can reach it to tell it so.

Promotion picks the most up-to-date standby (highest log position), replays remaining WAL, increments an epoch or term number, and updates routing — DNS, a proxy, a config service, or client discovery — to point at the new primary. Epochs make stale leaders detectable: every write carries the epoch, and storage or replicas reject writes from older epochs.

```
RTO = detect_time + promote_time + client_redirect_time
false_positive_cost = split-brain risk; false_negative_cost = downtime
lease: leader may write only while now < lease_expiry (with clock-skew margin)
```

Fencing mechanisms include revoking the old primary's credentials or network access (STONITH — shoot the other node in the head — in clustering), storage-level reservations, and application-level epoch checks on every write path. Client behaviour completes the picture: connection pools must drop dead endpoints, retry with backoff and jitter, and rediscover the new primary instead of hammering the corpse. Planned failover (for upgrades) reuses the same path with draining, and should be routine enough that unplanned failover is not a novel procedure.

## Worked example

Hypothetical: a PostgreSQL primary with a synchronous standby uses 5-second heartbeats and declares failure after three misses plus quorum confirmation from a witness — about 15–20 seconds. Promotion replays the final WAL and flips a proxy endpoint in another 10 seconds; clients reconnect within their pool timeout, so user-visible write unavailability is roughly 30–45 seconds. Now remove fencing: the old primary was merely partitioned, keeps accepting writes from a stale application server for two minutes, and on rejoin has transactions the new primary never saw. Recovery becomes manual reconciliation of divergent histories. Thirty seconds of downtime was the cheap outcome; the design goal is ensuring it is the worst outcome.

## Comparisons & trade-offs

| Option | Strengths | Costs / when it loses |
|---|---|---|
| Heartbeat timeout only | Simple, fast detection | Partition or GC pause triggers false promotion and split-brain |
| Quorum/witness confirmation | Majority evidence before promotion; fewer false positives | Needs odd node counts and witness placement care |
| Lease-based leadership | Authority self-expires; partitioned leader stops on its own | Clock-skew margins lengthen effective failover; renewal load |
| Epoch/term fencing on writes | Stale leaders rejected by storage even if alive | Every write path must check epoch; bypass paths break the guarantee |

## Failure modes & traps

- Promoting on a single observer's missed heartbeats while the primary is healthy but network-partitioned from that observer.
- No fencing, so the old primary continues accepting writes and creates a divergent history requiring manual merge.
- Choosing a standby that is behind on replication because lag was not part of promotion criteria, silently discarding committed-looking writes.
- Clients with cached DNS or pooled connections to the dead primary retrying it for minutes after promotion completed.
- Failover automation that has never run in anger, deadlocking on a lock or missing credential during the first real incident.
- Both sides of a partition promoting their own primary because quorum was configured with even numbers or a single witness in the failed site.

## Interview follow-ups

**Q1. Why is fencing more important than fast detection?** Detection under partition is inherently uncertain; fencing bounds the damage when detection is wrong, preventing dual primaries and divergent writes.

**Q2. How do leases help?** Leadership expires unless renewed, so an isolated primary stops writing by itself within the lease term plus clock-skew margin, without needing to be reached.

**Q3. What determines RTO?** Detection timeout, promotion work such as WAL replay, and client redirection through DNS/proxy/pool refresh — the last is often the longest tail.

**Q4. How do you test failover safely?** Regular planned failovers for maintenance, game days killing primaries in production-like conditions, and verifying clients reconnect and epochs reject stale writes.

## Cheat sheet

- Failover = detection + promotion + fencing; fencing bounds wrong detection.
- Quorum/majority evidence beats single-observer heartbeats.
- Leases self-expire leadership; epochs reject stale-leader writes.
- RTO = detect + promote + client redirect; pools/DNS often dominate.
- Split-brain with divergent writes is worse than brief downtime.

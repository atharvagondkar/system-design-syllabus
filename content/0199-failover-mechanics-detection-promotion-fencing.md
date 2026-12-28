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

## Deep dive — derivations, edge cases and decision rules

Failure detection is a hypothesis test with asymmetric costs, and phi-accrual detectors make the trade explicit. Heartbeats arrive with mean interval $\mu$ and standard deviation $\sigma$; when silence lasts $t$, the detector estimates the probability that a live node's heartbeat would be delayed at least that long, and reports $\phi = -\log_{10}(P_{later})$. Thresholding $\phi$ adapts to jitter: a link with stable 1-second heartbeats triggers suspicion quickly, while a lossy WAN link earns more patience automatically. The fundamental limit remains: no detector distinguishes a crashed primary from a partitioned one, because both present as silence. Quorum changes the question from "is it dead?" to "can a majority agree on a successor?", which is answerable. With $2f+1$ witnesses, $f$ can be unreachable while a majority still forms, and two disjoint majorities cannot both exist, which is the actual split-brain prevention mechanism.

$$
\phi(t) = -\log_{10} P(\text{heartbeat delay} > t), \qquad
quorum = f+1 \text{ of } 2f+1, \qquad
RTO = T_{detect} + T_{promote} + T_{redirect}
$$

Leases add a time-based fence: if a leader holds a lease of length $L$ and clock skew is bounded by $\epsilon$, a successor must wait until $L + \epsilon$ after the last renewal before safely assuming leadership, unless storage checks epochs. Shortening $L$ speeds failover but increases renewal traffic and false expiry under pauses; a garbage-collection pause longer than $L$ makes a healthy leader lose authority, which is safe only if epoch fencing rejects its subsequent writes. Promotion choice also has arithmetic: picking a standby lagging by $B$ bytes of WAL adds replay time $B / replay\ rate$ to RTO, or discards those transactions if promoted without replay.

**Second hypothetical example.** Hypothetical: a database cluster uses 2-second heartbeats, declares suspicion after 10 seconds of silence, confirms with a three-witness quorum in 3 seconds, promotes a standby lagging 240 MB of WAL replaying at 80 MB/s (3 seconds), and clients redirect through a proxy in 4 seconds. RTO is about $10+3+3+4 = 20$ seconds. Sensitivity: halving heartbeat interval to 1 second and suspicion threshold to 5 seconds cuts detection to about 5 seconds and RTO to 15, but a single 6-second GC pause now triggers a needless failover. If WAL lag doubles to 480 MB because the standby was busy with backups, replay adds 6 seconds and RTO becomes 23; if lag grows to 4 GB, replay alone is 50 seconds and dominates everything else, arguing for lag-based promotion eligibility rather than faster heartbeats.

More edge cases: a primary that is alive but its disk is full, accepting connections and failing writes, so liveness checks pass while the service is down; fencing that revokes credentials but leaves long-lived connections authenticated; a witness placed in the same failure domain as the primary, so quorum fails exactly when needed; failover during a deploy, when the standby runs different schema versions; and automated failback flapping between two nodes each believing the other is faulty. Time itself is a dependency: NTP steps can expire leases early or extend them. Finally, clients that cache the primary's address in a connection pool with no maximum lifetime can pin traffic to a fenced node indefinitely, turning correct server-side failover into a client-side outage.

Decision rules: if writes must never diverge, then require quorum plus epoch fencing before promotion, because detection alone cannot prove death. If RTO budget is under a minute, then shorten detection but keep fencing, because false positives become likely and must be harmless. If standby lag exceeds a threshold, then exclude it from promotion or accept and announce data loss, because silent RPO violation is worse than longer RTO. If clock skew cannot be bounded, then prefer epoch checks over pure leases, because time-based authority rests on the skew assumption. If clients cannot rediscover endpoints quickly, then put a proxy in front, because redirect time will otherwise dominate RTO.

### Sources

- [PostgreSQL high availability documentation](https://www.postgresql.org/docs/current/high-availability.html)
- [etcd API guarantees](https://etcd.io/docs/v3.5/learning/api_guarantees/)

## Cheat sheet

- Failover = detection + promotion + fencing; fencing bounds wrong detection.
- Quorum/majority evidence beats single-observer heartbeats.
- Leases self-expire leadership; epochs reject stale-leader writes.
- RTO = detect + promote + client redirect; pools/DNS often dominate.
- Split-brain with divergent writes is worse than brief downtime.

---
title: Leader–follower replication and replication lag
group: 5 · Databases
order: 91
---
# Leader–follower replication and replication lag

> 5.2 Replication & partitioning · Priority P0
## Definition

Leader–follower replication (also primary–replica or master–slave) designates one node, the leader, to accept all writes, and streams its change log to follower nodes that apply the same changes and serve reads. Replication lag is the delay between a write committing on the leader and becoming visible on a follower — milliseconds in healthy same-datacentre setups, seconds to minutes under load, network trouble, or long-running transactions on the follower. The model is the default scaling story for relational databases because it preserves a single write order and strong consistency on the leader, while its cracks all come from lag and failover.

## Intuition

One author writes the book; printing presses elsewhere reproduce each new page as it arrives. Readers at a press see the book as of the last page that press received. Usually that is moments behind the author, so nobody notices. But a reader who just handed the author a correction and then checks at a press may not see their own correction — read-your-writes violated — and during a busy period the presses fall pages behind. If the author disappears, a press must be promoted to author, and any pages that never reached it are lost or must be reconciled.

## Diagram

```text
Writes --> Leader --WAL/binlog stream--> Follower A (lag ms-s)
                      |---------------> Follower B (lag varies)
Reads: leader (fresh) or followers (stale by lag)
Lag causes read-your-writes violations; route sensitive reads to leader.
```

## How it works

**Mechanics.** The leader appends changes to its WAL/binlog; followers stream and replay them. Physical replication ships page-level changes (Postgres streaming replication); logical replication ships row-level changes, enabling selective tables and cross-version upgrades. Followers apply changes in leader order, preserving transactional consistency at each replay point — a follower is always at some past consistent state of the leader, never a torn mixture (assuming correct implementation).

**Synchronous vs asynchronous.** Asynchronous replication acknowledges commits without waiting for followers: lowest latency, but a leader crash can lose the last unreplicated commits. Synchronous replication waits for at least one follower to confirm receipt (or apply, depending on level) before acknowledging: no committed-data loss on failover, at the cost of commit latency tied to follower round trip and availability coupling — if the synchronous follower dies, writes stall or degrade to async by policy. Semi-synchronous and quorum variants (wait for k of n) split the difference.

```
commit latency (async)  ≈ local WAL fsync
commit latency (sync)   ≈ local fsync + RTT to follower + follower fsync
lag under load: follower apply rate < leader write rate => lag grows unboundedly
```

**Lag causes and measurement.** Follower apply is often single-threaded per database (parallel apply helps), so a write burst, a huge transaction, DDL, or a follower busy serving heavy reads all inflate lag. Measure lag in time and bytes/transactions behind; alert on both. Long-running read queries on followers can also block replay of conflicting changes (Postgres hot standby conflicts), forcing a choice: cancel the query or delay replay.

**Read routing consequences.** Sending reads to followers scales read throughput but exposes staleness. Standard mitigations: read-your-writes routing (after a write, read from leader or wait for follower to reach the write's LSN — "monotonic reads" via session stickiness or LSN tokens), routing latency-tolerant reads (analytics, recommendations) to followers and correctness-critical reads (balance after payment) to the leader, and showing users their own just-written data from the write response rather than re-reading.

**Failover.** Promoting a follower requires fencing the old leader (so it cannot accept writes as a zombie), choosing the most up-to-date follower, and redirecting clients. Managed services automate this; hand-rolled failover is where split-brain and data loss live. Replication slots/connections also create operational coupling: a dead follower can cause WAL to accumulate on the leader until disk pressure forces action.

## Worked example (hypothetical)

Hypothetical: a SaaS app, leader handling 3,000 writes/sec, three followers serving 30,000 reads/sec. Normal lag is 50–200 ms. A user updates their profile picture, the app writes to the leader, then the next page load reads from a follower 150 ms behind and shows the old picture; the user re-uploads, confused. Fix: after writes, pin that session's reads to the leader for, say, 5 seconds, or pass the commit LSN and have the read wait/retry until the follower's replay LSN passes it (bounded wait, then fall back to leader). Cost: a small fraction of reads hit the leader. Separately, a nightly analytics job on one follower runs 20-minute queries; replay conflicts push that follower's lag to 90 seconds, so the router must exclude followers whose lag exceeds a threshold (e.g. 2 seconds) from user-facing reads. Both fixes are standard; naming them is the interview differentiator.

## Comparisons & trade-offs

| Dimension | Async replication | Sync replication |
|---|---|---|
| Commit latency | Local only | + follower RTT and fsync |
| Data loss on leader crash | Last unreplicated commits | None (for acked commits) |
| Availability coupling | Leader independent | Follower outage can stall writes |
| Read staleness | Lag-dependent | Still lag on non-sync followers |
| Typical use | Read scaling, cross-region | HA pair in one region |

## Failure modes & traps

- **Read-your-writes violations** after writes routed to lagging followers — the most user-visible lag bug.
- **Unbounded lag under write bursts** when follower apply throughput is lower than leader write rate; lag is a queue, and queues grow.
- **Failover data loss** with async replication, plus split-brain if the old leader is not fenced.
- **WAL accumulation** from dead followers/replication slots filling the leader's disk.
- **Heavy reads on followers** starving replay and inflating the very lag that makes follower reads wrong.
- **Assuming followers fix write scaling:** all writes still serialise through one leader; followers scale reads only.

## Interview follow-ups

**Q: How do you guarantee read-your-writes with followers?** A: Route post-write reads to the leader briefly, or track commit LSN and wait for follower replay to pass it before serving the read from a follower.

**Q: Sync vs async replication trade-off?** A: Sync removes committed-data loss on failover but couples commit latency and availability to the follower; async is faster and decoupled but can lose recent commits.

**Q: What causes replication lag to spike?** A: Write bursts exceeding apply throughput, large transactions, DDL, follower read load, network issues, and replay conflicts with long queries.

**Q: What must failover get right?** A: Fence the old leader, promote the most current follower, redirect clients, and handle the possibility that async commits were lost.

**Q: Do followers help a write-bound system?** A: No — writes still go through one leader; write scaling needs partitioning/sharding or a different replication model.

## Cheat sheet

- One writer, many readers; followers are past-consistent snapshots of the leader.
- Lag breaks read-your-writes; fix with leader pinning or LSN waits.
- Async = fast, possible loss; sync = safe, coupled latency/availability.
- Exclude lagging followers from user reads; fence on failover.

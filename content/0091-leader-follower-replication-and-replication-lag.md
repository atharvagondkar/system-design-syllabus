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

## Deep dive — derivations, edge cases and decision rules

Lag is best modelled as a queue, not a fixed delay. Let the leader generate WAL at rate $\lambda$ bytes/s and a follower replay at rate $\mu$ bytes/s. If $B(t)$ is the backlog in bytes, then whenever $B(t) > 0$, $dB/dt = \lambda - \mu$, and the time lag a reader experiences is approximately $B(t)/\mu$, because the follower needs that long to replay everything already queued ahead of a new commit. Two consequences follow immediately. First, stability requires $\lambda < \mu$ on average, not merely at the median: a follower whose replay rate equals the leader's average write rate has no headroom to drain bursts, so lag performs a random walk and any excursion persists. Second, recovery time is governed by headroom, not by backlog alone: draining a backlog $B$ while writes continue takes $B/(\mu - \lambda)$, which explodes as utilisation $\rho = \lambda/\mu$ approaches 1. Synchronous commit latency is $L_{local} + RTT + L_{remote\ fsync}$: a cross-region RTT of 80 ms caps a single-threaded writer near 12 commits/s regardless of disk speed.

$$T_{drain} = \frac{B}{\mu - \lambda}, \qquad \rho = \frac{\lambda}{\mu} < 1 \text{ required for bounded lag}$$

**Second worked example (hypothetical).** Consider a payments ledger, distinct from the profile-picture case above, writing 40 MB/s of WAL at peak. A follower replays at 50 MB/s when idle but only 35 MB/s while serving reporting queries, because replay competes for buffer cache and I/O. During a 10-minute reporting window, $\lambda - \mu = 5$ MB/s, so backlog grows to $5 \times 600 = 3{,}000$ MB, i.e. time lag of roughly $3000/35 \approx 86$ seconds. When the report ends, headroom is $50 - 40 = 10$ MB/s, so draining takes $3000/10 = 300$ seconds — five more minutes of stale reads after the cause has gone. Sensitivity: if peak WAL were 45 MB/s instead, headroom after the report falls to 5 MB/s and drain time doubles to 10 minutes; if reporting throttled replay only to 42 MB/s, backlog after 10 minutes is zero because $\mu > \lambda$ throughout. The design lever is therefore not "add followers" but "guarantee replay headroom": cap reporting concurrency, give replay I/O priority, or move reporting to a dedicated follower excluded from user reads.

**Edge cases and failure analysis.** A single huge transaction is a lag spike in disguise: followers typically cannot expose its effects until the commit record replays, so a 5 GB batch update appears as zero lag, then a step jump, and read-your-writes checks based on wall-clock time misfire. Clock-based lag metrics (`now() - pg_last_xact_replay_timestamp()`) also report growing "lag" on an idle system simply because no new transaction has replayed, so alerting on time lag alone pages people for a healthy, quiet database; byte lag and time lag must be read together. Replication slots invert the failure: a follower that dies while holding a slot forces the leader to retain WAL indefinitely, converting a follower outage into leader disk exhaustion — set a maximum slot WAL retention and accept that a long-dead follower must re-sync from scratch. A failover promoting a follower while the old leader still accepts writes creates divergent WAL streams that cannot be merged automatically.

**Decision rules.** Keep sustained replay utilisation below roughly $\rho \le 0.7$ so bursts drain in bounded time; treat $\rho > 0.85$ for more than a few minutes as a capacity incident, not a tuning issue. Route a read to a follower only if measured lag is under your freshness budget (for example 1 s for user-facing reads, 60 s for analytics) and remove followers breaching it automatically. Use synchronous replication only within a region where RTT is a few milliseconds and the cost of losing even one acknowledged commit exceeds the latency cost; use async across regions and state the resulting recovery point objective in seconds of transactions, not "near zero". Bound slot WAL retention to a fraction of leader disk (say 10–20%) so a dead follower cannot fill the leader. For read-your-writes, prefer LSN-token waits with a short bound (e.g. wait up to 500 ms, then read the leader) over fixed time-based session pinning, because the token is exact while the timer is a guess that fails precisely during lag spikes.

### Sources

- [PostgreSQL documentation: Log-Shipping Standby Servers](https://www.postgresql.org/docs/current/warm-standby.html)
- [MySQL 8.0 Reference Manual: Replication](https://dev.mysql.com/doc/refman/8.0/en/replication.html)

## Cheat sheet

- One writer, many readers; followers are past-consistent snapshots of the leader.
- Lag breaks read-your-writes; fix with leader pinning or LSN waits.
- Async = fast, possible loss; sync = safe, coupled latency/availability.
- Exclude lagging followers from user reads; fence on failover.

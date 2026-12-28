---
title: Raft: leader election, log replication, safety
group: 6 · Distributed systems theory
order: 124
---
# Raft: leader election, log replication, safety

> 6.2 Consensus & coordination · Priority P0

## Definition

Raft is a consensus algorithm for replicating a log across servers so they behave as one reliable state machine despite crashes. It decomposes consensus into leader election, log replication and safety rules. At any time each server is leader, follower or candidate; time is divided into terms, each with at most one leader. Clients send commands to the leader, which appends them to its log, replicates to followers, and marks entries committed once a majority stores them; committed entries are applied to the state machine in order on every server.

## Intuition

Raft's insight is understandability through a strong leader: instead of peers negotiating every decision, one leader sequences everything and followers passively copy. If the leader dies, followers notice missing heartbeats, elect a replacement from among the most up-to-date logs, and continue. Majority quorums are the safety net: any two majorities overlap, so a new leader necessarily contains every committed entry, and two leaders in the same term are impossible.

## Diagram

```text
Followers --election timeout, no heartbeat--> Candidate (term+1)
Candidate --RequestVote--> majority grants --> Leader
Leader --AppendEntries (log)--> Followers; commit when majority stored
Safety: one leader per term; committed entries never lost/overwritten.
```

## How it works / Formal theory

Election: followers that hear nothing for a randomised election timeout (typically 150–300 ms in the paper) become candidates, increment term, vote for themselves and request votes. A candidate wins with a majority, provided its log is at least as up-to-date as voters' (compare last log term, then length). Randomised timeouts make split votes rare and self-resolving.

Replication: the leader appends entries, sends AppendEntries RPCs (also heartbeats), and advances the commit index when a majority has stored an entry from its current term. Followers delete conflicting suffixes to match the leader's log. Safety rests on: election restriction (only up-to-date logs can lead), leader completeness (committed entries appear in every future leader), and state-machine safety (same index + term ⇒ same command everywhere). Membership changes use joint consensus or single-server changes; snapshots compact the log.

```
Cluster 3: tolerates 1 failure. Cluster 5: tolerates 2. Cluster 4: tolerates 1 (worse value).
Commit rule: entry committed when stored on majority AND from leader's current term.
Election timeout >> heartbeat interval (e.g. 150-300 ms vs 50 ms) to avoid false elections.
```

Linearizable reads need care: a deposed leader may not know it was replaced, so reads use leader leases, ReadIndex (confirm leadership with a heartbeat round), or go through the log.

## Worked example (hypothetical)

Hypothetical: a 5-node Raft group for configuration data, heartbeat 50 ms, election timeout 150–300 ms randomised. The leader crashes. Followers miss heartbeats; the first timeout fires after ~170 ms, that follower becomes candidate for term 42, collects votes from 2 others (majority of 5 = 3 including itself), and leads within roughly 200–300 ms of the crash. Writes pause during election but none committed are lost: any entry stored on 3 of 5 nodes intersects the 3 voters, and the election restriction ensures the winner holds it. Uncommitted entries on the old leader may be overwritten — clients must handle ambiguous outcomes with idempotency keys or session tracking. Throughput is leader-bound: batching and pipelining let production Raft (etcd, CockroachDB ranges) sustain tens of thousands of writes/sec per group.

## Comparisons & trade-offs

| Aspect | Raft | Multi-Paxos | Leaderless quorum |
| --- | --- | --- | --- |
| Ordering | Single leader sequences log | Leader sequences after prepare phase | No total order; siblings possible |
| Failover | Election, ~hundreds of ms | Leader re-election similar | No failover; any node serves |
| Availability | Majority required | Majority required | Sloppy quorum can exceed majority availability |
| Read consistency | Lease/ReadIndex for linearizable | Similar techniques | R+W>N plus reconciliation |
| Understandability | Designed for it | Notoriously subtle | Simple ops, hard conflict semantics |

## Failure modes & traps

- Even cluster sizes: 4 nodes tolerate 1 failure like 3, with more cost and slower elections. Use 3 or 5.
- Serving linearizable reads from a possibly-deposed leader without lease/ReadIndex checks.
- Election timeouts too tight versus GC pauses or network jitter, causing flapping leadership.
- One giant Raft group for all data: leader throughput and snapshot size become the ceiling; shard into many groups (multi-Raft).
- Assuming committed means applied everywhere; followers apply asynchronously, so follower reads lag.

## Interview follow-ups

**Q: Why randomised election timeouts?** A: To desynchronise candidates so one usually wins before others start competing elections; fixed timeouts cause repeated split votes.

**Q: What prevents two leaders in one term?** A: Each server votes once per term and winning needs a majority; two majorities intersect, so both cannot win.

**Q: Why can a leader only commit current-term entries by counting replicas?** A: An old-term entry stored on a majority might still be overwritten by a future leader; committing a current-term entry commits the prefix safely (the paper's Figure 8 scenario).

**Q: How scale Raft beyond one leader?** A: Multi-Raft: shard data into ranges, each with its own group and leader, balancing leaders across nodes (CockroachDB, TiKV).

**Q: Raft vs Paxos in one line?** A: Same guarantees; Raft trades some generality for a strong-leader structure that is easier to implement correctly.

Operationally, Raft groups need disk-fsync discipline (a vote or log entry acknowledged before fsync can be lost and break safety), snapshot transfer for lagging followers, and membership-change care during node replacement. Monitoring should cover leader changes per hour, commit latency, follower lag in entries, and snapshot size. Frequent elections are a symptom — of overloaded leaders, tight timeouts, or network trouble — and treating them as normal hides the underlying fault until a partition makes it decisive.

## Deep dive — derivations, edge cases and decision rules

### Why the election restriction proves leader completeness

Raft's safety argument is a chain of three implications. First, one leader per term: winning requires a majority of votes, each server votes once per term, and any two majorities of an $n$-server cluster intersect in at least $2\lceil (n+1)/2 \rceil - n$ servers, which is 1 for odd $n$; that intersecting server cannot have voted for two candidates, so at most one candidate wins. Second, the election restriction — a voter rejects a candidate whose log is less up-to-date, comparing last entry term first, then length — ensures the winner's log is at least as current as a majority of servers. Third, a committed entry sits on a majority, so the voter's majority and the entry's majority intersect at some server holding the entry; since the winner's log is at least as up-to-date as that server's, and logs only diverge by suffix truncation from a common prefix, the winner must contain the committed entry. That is leader completeness, and it is why committed entries survive every subsequent election. The commit rule's current-term restriction closes the remaining hole: an entry from an older term stored on a majority might still be overwritten, because a future leader could have a longer log from a higher term without it; only when a current-term entry above it commits does the prefix become safe.

$$
\text{majority} = \left\lfloor \frac{n}{2} \right\rfloor + 1, \qquad \text{failures tolerated} = \left\lfloor \frac{n-1}{2} \right\rfloor, \qquad n=3 \Rightarrow 1,\;\; n=5 \Rightarrow 2,\;\; n=7 \Rightarrow 3
$$

### Second worked example (hypothetical): sizing a seven-node group across zones

Hypothetical: a metadata service considers 3, 5, or 7 nodes spread over three availability zones with 1 ms intra-zone and 4 ms inter-zone round trips, heartbeat 50 ms, election timeout 300–600 ms. Availability against independent node failures at 99.9% per node: a 3-node group needs 2 up, succeeding about 99.9997% of the time; 5 nodes need 3 up, about 99.99999%; 7 nodes need 4 up, marginally better still. The costs move the other way. Commit latency is set by the majority-th fastest acknowledgement: with 7 nodes the leader waits for 3 follower acks, still fast, but every write now fans out to 6 followers, doubling replication traffic versus 5 nodes, and election requires 4 votes, so a zone loss removing 3 of 7 nodes leaves exactly 4 — quorum survives with zero margin, and one additional slow node stalls commits. Sensitivity to correlated failure dominates: if a whole zone fails with probability 0.1% in a month, a 3-node group with one node per zone keeps quorum through any single zone loss, while a 7-node group placed 3-2-2 also survives but with less headroom for a second fault during repair.

### Edge cases and failure analysis

Disk behaviour is the silent safety dependency: a server that acknowledges a vote or log entry before fsync, then crashes and restarts, can vote again in the same term or lose an entry counted toward commit, voiding the intersection argument. Pre-vote is the standard guard against a partitioned node inflating its term and disrupting a healthy leader on return; without it, a node isolated for an hour rejoins with a huge term and forces an unnecessary election. Snapshot transfer is another edge: a follower too far behind receives a snapshot, and applying it must not resurrect state the leader has since overwritten. Membership change during leader failure is the most delicate operation, since two overlapping configurations must each retain a majority intersection.

### Decision rules

Use 3 nodes for most control-plane data and 5 when two simultaneous failures or rolling maintenance without quorum risk is required; avoid even sizes and treat 7 as exceptional. Set election timeout at least 10 times the heartbeat interval and at least 5 times the p99 heartbeat round trip including fsync and GC pauses — for example 50 ms heartbeats with 500–1000 ms timeouts on loaded JVM nodes, tighter only on measured-quiet systems. Enable pre-vote wherever partitions or long pauses are plausible. Require fsync-before-acknowledge for votes and log appends, and alert if leader changes exceed roughly one per hour in steady state, since flapping signals overload or network trouble rather than normal operation. Serve linearizable reads through ReadIndex by default; accept lease reads only with monitored clock skew bounded well inside the lease margin.

### Sources

- [Raft paper and resources](https://raft.github.io/)
- [etcd documentation (production Raft implementation)](https://etcd.io/docs/)## Cheat sheet

- Terms, one leader per term, majority quorums intersect.
- Election restriction + commit rule ⇒ leader completeness, no committed loss.
- 3 nodes tolerate 1 failure, 5 tolerate 2; avoid even sizes.
- Election timeout randomised, ≫ heartbeat interval.
- Linearizable reads need lease or ReadIndex; follower reads may lag.

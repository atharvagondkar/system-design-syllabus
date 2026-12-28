---
title: Quorum reads/writes: R + W > N
group: 6 · Distributed systems theory
order: 119
---
# Quorum reads/writes: R + W > N

> 6.1 Consistency & CAP · Priority P0

## Definition

Quorum replication stores each item on **N** replicas; writes need acknowledgement from **W**, reads consult **R**. If **R + W > N**, every read quorum intersects every write quorum in at least one replica, so the latest completed write is always present in the read set — the arithmetic behind Dynamo-style tunable consistency. If R + W ≤ N, a read may miss the newest write entirely.

## Intuition

N=3, W=2, R=2: any two replicas you read share a member with any two that stored the last write, and that member carries the new version for version comparison to select. Drop to R=1 and your one replica may be exactly the one that missed the write. Quorums make consistency a dial: shift work to reads (high R, low W), to writes (low R, high W), or balance — while tolerating N − max(R, W) unavailable replicas.

## Diagram

```text
N replicas; write acked by W, read from R
  R + W > N  => read quorum intersects write quorum (sees latest)
  e.g. N=3, W=2, R=2 (QUORUM/QUORUM); W=3,R=1 fast reads, fragile writes
Quorum intersection needs version comparison + read repair to converge.
```

## How it works / Formal theory

```
Intersection size >= R + W - N          (pigeonhole)
Strong quorum consistency:  R + W > N
Failures tolerated:         N - max(R, W)
N=3: W=2,R=2 balanced | W=3,R=1 fast reads | W=1,R=3 fast writes | W=2,R=1 eventual reads
N=5: W=3,R=3 tolerates 2 failures
```

Precision caveats: intersection guarantees the newest version is *present*, but the reader must compare versions and read-repair stale replicas. Concurrent writes landing on different overlapping quorums create sibling versions needing reconciliation, so quorum arithmetic alone is not linearizability. Sloppy quorums with hinted handoff deliberately break intersection for availability. Latency is set by the slowest response actually awaited — the R-th fastest of N — so quorums trim tail latency versus waiting for all replicas.

Quorums also interact with data placement. In multi-datacentre deployments, N is often per-datacentre replication factor with consistency levels such as LOCAL_QUORUM and EACH_QUORUM in Cassandra: LOCAL_QUORUM intersects within one datacentre for low latency while remote datacentres converge asynchronously, whereas EACH_QUORUM requires a quorum everywhere and couples write availability to every region's health. The arithmetic is unchanged, but the failure domains the arithmetic assumes become explicit. A quorum spanning three racks in one building tolerates node failure, not building failure, whatever R and W say.

Read repair and anti-entropy determine how quickly the system returns to full redundancy after failures. A write acknowledged by W=2 of 3 leaves one replica stale; reads that encounter it repair it, and background anti-entropy (Merkle-tree comparison) catches replicas nobody reads. Until repair completes, a second failure can still lose the write or force reads to the stale copy, so repair speed is part of the real durability story, not an operational afterthought.

## Worked example (hypothetical)

Hypothetical: N=3 across three zones, each replica independently down 1% of the time. W=2, R=2: writes fail only if at least 2 are down, probability ≈ 3 × 0.01² × 0.99 + 0.01³ ≈ 0.03%, so ~99.97% availability for both reads and writes. W=3, R=1: reads fail only if all three are down (~10⁻⁶) but writes fail if any one is down (~2.97%) — right for a rarely-changing catalogue. Latency: with replica p99 of 20 ms, R=2 waits for the second-fastest of three, landing read p99 nearer 8–12 ms in practice. Correlated zone failures dominate real calculations; independence is the labelled simplification.

## Comparisons & trade-offs

| Config (N=3) | R+W>N | Tolerates down | Read cost | Write cost | Use |
| --- | --- | --- | --- | --- | --- |
| W=2,R=2 | Yes | 1 | 2 | 2 | Balanced default |
| W=3,R=1 | Yes | 0 (writes) | 1 | 3 | Read-heavy, rare writes |
| W=1,R=3 | Yes | 0 (reads) | 3 | 1 | Write-heavy ingest |
| W=2,R=1 | No | 1 write / 2 read | 1 | 2 | Eventual reads, low latency |
| W=1,R=1 | No | 2 | 1 | 1 | Max availability, conflicts |

## Failure modes & traps

- Claiming R+W>N alone yields linearizability; concurrent writes and sloppy quorums break it.
- Taking the first read response instead of comparing versions and repairing.
- Even N with majority quorums (N=4, W=R=3) pays more to tolerate the same one failure as N=3.
- W=1 buys availability with durability: one crash can erase acknowledged writes.
- Assuming independent failures across replicas sharing a zone or deploy pipeline.

## Interview follow-ups

**Q: N=5, tolerate 2 failures, strong reads?** A: W=3, R=3. W=4, R=2 also intersects but writes tolerate only one failure.

**Q: Why do quorums help tail latency?** A: You wait for the R-th fastest response and discard stragglers; hedged requests exploit the same effect.

**Q: What breaks first with W=1?** A: Durability and freshness — R must be N to guarantee seeing the write, and a single crash can lose it.

**Q: Cassandra mapping?** A: ONE/QUORUM/ALL set R or W per operation; QUORUM = ⌊N/2⌋+1, so QUORUM+QUORUM > N for odd N.

**Q: Quorum vs Raft?** A: Raft adds leader and log order for linearizable operations and clean failover; leaderless quorums accept sibling conflicts for availability and no leader bottleneck.

Operationally, monitor quorum health directly: how often reads or writes fall back to fewer replicas than configured, repair backlog, and per-replica lag. A system configured W=2, R=2 that routinely acknowledges writes on one replica because of timeouts and retries is not delivering quorum consistency, whatever the configuration file says. Dashboards should show achieved consistency, sampled by comparing versions across replicas, alongside configured consistency. The gap between the two is where silent data-loss and stale-read incidents live.

## Deep dive — derivations, edge cases and decision rules

Quorum arithmetic is pigeonhole plus probability. Intersection size is at least $R + W - N$, but the operational quantities are availability and latency as functions of replica failure probability $p$ and response-time distribution. Assuming independent replica failures, a quorum operation succeeds when at least $Q$ of $N$ replicas respond, giving availability $A(Q) = \sum_{i=Q}^{N} \binom{N}{i} (1-p)^i p^{N-i}$ separately for reads ($Q=R$) and writes ($Q=W$). Latency is an order statistic: waiting for the $Q$-th fastest of $N$ responses means the latency distribution is $F_{(Q)}(t) = P(\text{at least } Q \text{ responses by } t)$, so raising $N$ while holding $Q$ fixed *improves* tail latency by giving more chances for fast responses, while raising $Q$ toward $N$ degrades it toward the slowest replica. Durability has the same shape: a write stored on $W$ replicas is lost only if all $W$ fail before repair, with probability roughly $p^W$ per repair window under independence — which is why $W=1$ is qualitatively different from $W=2$, not merely incrementally worse:

$$
A(Q) = \sum_{i=Q}^{N} \binom{N}{i} (1-p)^i p^{N-i}, \qquad P(\text{write lost before repair}) \approx p^{W}
$$

The independence assumption is the fragile part: shared racks, zones, deploy pipelines, and software versions correlate failures, so real availability is bounded by the probability of the largest correlated failure domain, whatever the binomial sum says.

**Second worked example (hypothetical).** Take a hypothetical time-series ingest store, distinct from the three-zone example above: $N=5$ replicas across five zones, each replica unavailable $p = 2\%$ of the time, write-heavy workload at 20,000 writes/s and 2,000 reads/s. Option one, $W=3, R=3$: write availability is $A(3) \approx 99.992\%$ (failure needs 3+ replicas down, about $10 \times 0.02^3 \approx 0.008\%$), and reads match. Option two, $W=2, R=4$ (still $R+W > N$): write availability rises to about $99.9997\%$ and write latency falls because only the second-fastest response is awaited, while read availability drops to $A(4) \approx 99.96\%$ and reads wait for the fourth-fastest — acceptable when reads are 10% of traffic and mostly batch analytics. Option three, $W=4, R=2$: mirrors option two, wrong direction for this workload. Sensitivity: if $p$ rises to 10% during a bad deploy week, $A(3)$ for $N=5$ falls to about 99.1%, while $W=2$ writes still succeed 99.86% of the time — the skewed configuration degrades more gracefully on the dominant operation. Latency sensitivity: with replica p99 of 30 ms, waiting for the 2nd of 5 gives operation p99 nearer 10–15 ms, while the 4th of 5 sits close to 25–30 ms, so the read/write skew buys write tail latency as well as availability. If failures correlate by zone pair, effective $N$ shrinks and both options need re-evaluation against zone-level $p$, not node-level.

Edge cases break the clean model in known ways. Sloppy quorums write to substitute nodes during failures, preserving availability while voiding intersection until hinted handoff completes — during that window $R+W>N$ is arithmetic without the guarantee. Concurrent writes to overlapping quorums produce siblings that version comparison cannot order, so quorum reads return conflicts, not a single latest value; last-write-wins resolution reintroduces clock-skew data loss. Read repair only fixes replicas that reads touch, so cold data can remain under-replicated indefinitely without anti-entropy. Tombstones for deletes must reach a quorum and survive until all replicas acknowledge, or deleted data resurrects when a stale replica rejoins. Finally, quorum sizes interact with compaction and repair load: aggressive repair after a failure competes with foreground traffic, temporarily raising $p$ for the surviving replicas precisely when redundancy is lowest.

Decision rules: pick $N$ odd (3 or 5) and place replicas so no single failure domain holds a majority. Choose the $R/W$ skew from the read/write ratio: shift cost to the rarer operation, keeping $R+W = N+1$ unless extra intersection margin is deliberately bought for durability. Require $W \ge 2$ whenever acknowledged writes must survive a single node loss, and treat $W=1$ as a cache, not a store. Compute availability with the binomial formula at realistic $p$ (including deploy windows, not just steady state) and check the correlated-failure bound separately; if either misses the SLO, change placement before changing $R$ and $W$. Monitor achieved quorum — the distribution of how many replicas actually acknowledged — and alert if more than about 0.1% of writes land below configured $W$, because silent fallback converts quorum consistency into eventual consistency without changing any configuration. Revisit the skew when the read/write ratio moves by an order of magnitude.

### Sources

- [Apache Cassandra documentation](https://cassandra.apache.org/doc/latest/)
- [Amazon DynamoDB documentation](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/HowItWorks.ReadConsistency.html)## Cheat sheet

- R + W > N ⇒ quorums intersect; pick highest version, read-repair.
- Failures tolerated = N − max(R, W); prefer odd N.
- W=2,R=2,N=3 balanced; skew R/W with the read/write ratio.
- Intersection ≠ linearizability under concurrent writes or sloppy quorums.

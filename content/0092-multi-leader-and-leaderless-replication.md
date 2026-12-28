---
title: Multi-leader and leaderless replication
group: 5 · Databases
order: 92
---
# Multi-leader and leaderless replication

> 5.2 Replication & partitioning · Priority P1
## Definition

Multi-leader replication allows writes on more than one node, each streaming its changes to the others; leaderless replication (Dynamo-style) lets any node accept writes for a key, coordinating through quorums of replicas. Both remove the single-writer bottleneck and tolerate datacentre/node loss gracefully, at the price of write conflicts: the same data can be modified concurrently in different places, and the system must detect and resolve divergent versions. Cassandra, DynamoDB, and Riak exemplify leaderless design; multi-leader appears in geo-distributed deployments of otherwise leader-based systems.

## Intuition

Single-leader is one author; multi-leader is several authors editing copies of the manuscript in different cities and mailing each other their changes — eventually everyone has all edits, but two authors may rewrite the same paragraph differently, and someone must decide the merged text. Leaderless goes further: there is no author at all, any copy can be edited, and correctness comes from asking enough copies. If you write to a majority and read from a majority, the majorities overlap, so a read always sees at least one copy of the latest write. That quorum overlap is the entire trick — and its limits define the consistency you actually get.

## Diagram

```text
Multi-leader:  Region A leader <==async==> Region B leader
               concurrent writes conflict; resolve LWW/merge/CRDT
Leaderless:    Client --> any node --> quorum of replicas (Dynamo-style)
               availability up, conflict resolution on read/write
```

## How it works

**Quorums.** With N replicas, write quorum W and read quorum R: if R + W > N, read and write sets intersect, guaranteeing a read sees the newest completed write (under idealised assumptions). Common settings: N=3, W=2, R=2 (balanced), or W=1, R=1 for maximum availability/latency with eventual consistency, or W=N for fast reads and fragile writes. Latency is set by the slowest of the quorum members you wait for, so quorums also bound tail latency better than waiting for all replicas.

```
N=3, W=2, R=2: R+W=4 > 3  => overlap, read sees latest write
N=3, W=1, R=1: no overlap guarantee => stale reads possible
availability: writes proceed while >= W replicas reachable
```

**Conflict detection and resolution.** Concurrent writes create sibling versions. Vector clocks/version vectors track causality: if version A causally precedes B, B wins silently; if concurrent, resolution is needed. Strategies: last-write-wins by timestamp (simple, silently loses data, clock-skew sensitive — Cassandra's default per-cell LWW), application-level merge (shopping-cart union in the original Dynamo paper), or CRDTs whose merge is mathematically convergent. Multi-leader systems similarly need conflict handling per row/column, plus topology care to avoid replication loops.

**Repair mechanisms.** Read repair: a quorum read noticing stale replicas writes the newest version back to them. Anti-entropy: background Merkle-tree comparison between replicas finds and fixes divergence. Hinted handoff: if a replica is down, another node stores the write with a hint and delivers it later, preserving availability at the cost of strict quorum semantics during the outage (sloppy quorums).

**Multi-leader specifics.** Each datacentre has a leader accepting local writes with low latency, replicating asynchronously to other datacentres. Conflicts are rarer than fully leaderless if users mostly write in one region, but cross-region concurrent edits to the same row still collide. Auto-increment keys, unique constraints, and foreign keys become hard or impossible across leaders; designs use UUIDs, partition data by region ownership, or accept application-level resolution.

**What you give up.** No global write order, no cheap multi-row transactions across partitions, no linearizable reads without extra coordination (quorum reads give strong-ish guarantees per key but concurrent writes and sloppy quorums erode them), and operational complexity in repair, tombstones, and conflict monitoring.

## Worked example (hypothetical)

Hypothetical: a global shopping-cart service, N=3 replicas per cart across regions, W=2, R=2. A user adds an item from their phone in one region while a tablet session removes a different item in another. Both writes succeed locally-ish (each reaching 2 replicas), creating concurrent versions. With LWW, one change silently vanishes — the classic lost-cart-item bug. With a CRDT-style observed-remove set or application merge (union of adds minus explicit removes), both changes survive. Availability maths: with W=2 of 3, writes tolerate one replica/region loss; during a partition isolating one region, that region cannot reach W=2 if replicas are spread 1-per-region, so writes there fail — unless you drop to W=1 locally and accept more conflicts on heal. Stating which side of that trade you choose, per operation, is the design.

## Comparisons & trade-offs

| Dimension | Single-leader | Multi-leader | Leaderless (quorum) |
|---|---|---|---|
| Write availability | Leader must be up | Any leader region | Any W replicas reachable |
| Write latency | To leader's region | Local region | Slowest of W |
| Conflicts | None | Cross-leader edits | Concurrent versions, siblings |
| Consistency | Strong on leader | Eventual across leaders | Tunable via R/W |
| Transactions | Full ACID locally | Very limited | Single-partition at best |
| Complexity | Failover | Conflict resolution | Repair, vectors, tombstones |

## Failure modes & traps

- **LWW silently discarding writes**, especially with skewed clocks — a fast clock wins conflicts it should lose.
- **Assuming quorum = linearizable:** concurrent writes, sloppy quorums, and hinted handoff all weaken the textbook guarantee.
- **Unique constraints across leaders** (usernames, emails) cannot be enforced without coordination; design around it or centralise that check.
- **Tombstone and repair debt:** deletes and divergence accumulate; without anti-entropy, replicas drift permanently.
- **Read repair storms** after outages, when every read finds stale replicas and writes back.
- **Multi-leader loops and lag** causing the same change to circulate or arrive after newer ones without causal tracking.

## Interview follow-ups

**Q: What does R + W > N buy you?** A: Read/write quorum overlap, so a read contacts at least one replica holding the latest completed write — strong per-key consistency under ideal assumptions.

**Q: How are concurrent writes resolved?** A: Vector clocks detect concurrency; resolution is LWW, application merge, or CRDTs, in increasing order of correctness and design effort.

**Q: When is multi-leader worth it?** A: Geo-distributed writes needing local latency and region-loss tolerance, where data can be partitioned by ownership or conflicts are mergeable.

**Q: What are hinted handoff and read repair?** A: Availability/repair mechanisms: store writes for down replicas elsewhere for later delivery, and fix stale replicas opportunistically during quorum reads.

**Q: Why can't leaderless stores enforce global uniqueness?** A: No node sees all writes synchronously; enforcing uniqueness needs consensus/coordination, contradicting the availability model.

## Deep dive — derivations, edge cases and decision rules

Quorum arithmetic is a statement about set intersection, and its availability side deserves the same rigour as its consistency side. With $N$ replicas, a write quorum $W$ and read quorum $R$ intersect in at least $R + W - N$ replicas, so $R + W > N$ guarantees at least one replica in every read set saw the last completed write — provided writes actually reached $W$ replicas of the *same* replica set and reads contact $R$ of that set. Availability is a binomial calculation: if each replica is independently up with probability $p$, a write succeeds with probability $\sum_{i=W}^{N} \binom{N}{i} p^i (1-p)^{N-i}$. For $N=3$, $W=2$, $p=0.99$, that is $3(0.99)^2(0.01) + (0.99)^3 \approx 0.9997$, better than a single node, while $W=3$ gives $0.99^3 \approx 0.970$, worse than one node. Waiting for the $W$-th fastest of $N$ replicas also trims tail latency: $W=2$ of $N=3$ ignores the slowest replica entirely. Conflict probability has its own derivation: if a key receives writes as a Poisson process at rate $\lambda_k$ and replication propagation takes $\Delta$ seconds, the chance a second write lands within the propagation window of the first is roughly $1 - e^{-\lambda_k \Delta} \approx \lambda_k \Delta$ for small values, so conflicts are negligible for cold keys and near-certain for a key written 100 times per second with 50 ms propagation.

$$P(\text{write available}) = \sum_{i=W}^{N} \binom{N}{i} p^i (1-p)^{N-i}, \qquad P(\text{conflict}) \approx 1 - e^{-\lambda_k \Delta}$$

**Second worked example (hypothetical).** Take a device-telemetry registry, not a shopping cart: $N=5$ replicas across three regions, each device reporting state every minute, 2 million devices, so about 33,000 writes/s spread over 2 million keys. Per-key $\lambda_k = 1/60$ s$^{-1}$ and cross-region $\Delta \approx 0.2$ s give conflict probability per write near $0.0033$, and since each write carries a device sequence number, even those resolve deterministically. Now compare quorum choices at $p = 0.995$ per replica. $W=3, R=3$: write availability is about $1 - 10(0.005)^3 \approx 0.9999988$ ignoring higher terms — effectively five nines from the quorum alone. $W=5, R=1$: writes succeed only $0.995^5 \approx 0.975$ of the time, so one replica's routine restart blocks all writes. $W=1, R=1$: availability is maximal but a read has only a $1/5$ chance of hitting the replica that took the last write before anti-entropy runs, so dashboards show stale device states for seconds to minutes. Correlated failure dominates: replicas sharing a region invalidate the independence assumption, so placement across failure domains matters more than exact $W$.

**Edge cases and failure analysis.** Last-write-wins with wall clocks is silently lossy under skew: if node A's clock runs 500 ms fast, its writes win every conflict for half a second of real time, and a later, correct write from node B is discarded as "older" — no error is raised anywhere. Sloppy quorums break the intersection proof precisely when you lean on them: during a partition, writes accepted by substitute nodes outside the replica set may not intersect a subsequent read quorum, so $R + W > N$ no longer implies freshness. Read repair can amplify load after an outage: if 20% of reads find a stale replica and each repair writes the full value, repair traffic adds a write load proportional to read rate exactly when the recovering node is weakest.

**Decision rules.** Choose $W$ and $R$ per operation, not per database: $W = R = \lfloor N/2 \rfloor + 1$ as the default for correctness-sensitive keys, $W=1$ only where losing or reordering writes is provably harmless (telemetry, presence), and never $W=N$ unless writes are rare and reads dominate overwhelmingly. Require $\lambda_k \Delta \ll 1$ — say under 0.01 — for any key using LWW; above that, use sequence numbers, CRDTs, or single-writer ownership per key. Keep tombstone grace periods longer than your longest plausible replica outage plus repair time (days, not hours, if nodes can be down over a weekend). Cap read-repair rate when a node rejoins. If a uniqueness or balance invariant must hold globally, do not approximate it with quorums: route that check through consensus or a single-leader partition and accept the latency.

### Sources

- [Apache Cassandra documentation: Dynamo architecture](https://cassandra.apache.org/doc/latest/cassandra/architecture/dynamo.html)
- [Amazon DynamoDB Developer Guide: How It Works](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/HowItWorks.html)

## Cheat sheet

- Quorum overlap R+W>N is the consistency mechanism; tune R/W per operation.
- Conflicts are inevitable; choose LWW vs merge vs CRDT consciously.
- Repair (read repair, anti-entropy, hinted handoff) keeps replicas converging.
- Give up global order, cross-partition transactions, cheap uniqueness.

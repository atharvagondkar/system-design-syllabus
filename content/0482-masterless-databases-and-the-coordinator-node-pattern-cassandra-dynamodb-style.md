---
title: Masterless databases and the coordinator-node pattern (Cassandra/DynamoDB style)
group: 5 · Databases
order: 482
---
# Masterless databases and the coordinator-node pattern (Cassandra/DynamoDB style)

> 5.2 Replication & partitioning · Priority high

## Definition

A masterless database has no single primary node that owns writes. Every node can accept a client request, and the node that happens to receive it becomes the coordinator for that request: it works out which nodes hold replicas of the key, forwards the read or write to them, waits for enough acknowledgements to satisfy the chosen consistency level, and returns the result. Apache Cassandra and Amazon DynamoDB are the canonical examples, both descending from the Dynamo design. Membership, failure detection and data placement are handled peer-to-peer, typically with gossip, rather than by a central controller.

## Intuition

Think of a library with no head librarian. Any desk can take your request. The clerk at that desk checks a shared catalogue rule to find which shelves hold copies of your book, walks to those shelves, and either fetches the newest copy or places your new edition on enough shelves before confirming. If one shelf is unreachable, the clerk leaves a note to shelve the copy later and still serves you, provided enough other shelves responded. No desk is special, so losing any one desk merely sends you to another.

## How it works / Formal theory

Data placement uses consistent hashing. Each node owns ranges of a hash ring, often split into many virtual nodes for balance. A key is hashed, and its replicas are the first $N$ distinct nodes encountered walking clockwise from that hash, where $N$ is the replication factor, commonly 3. Writes and reads carry consistency levels: a write must be acknowledged by $W$ replicas and a read must hear from $R$ replicas. Quorum intersection requires $R + W > N$, which guarantees that a read quorum overlaps the latest write quorum in at least one node, so the reader can discover the newest version. With $N = 3$, the popular setting $R = W = 2$ tolerates one replica failure for both reads and writes; $W = 1$ maximises write availability but reads may miss recent writes unless $R = 3$.

The coordinator sends the mutation to all $N$ replicas but waits for only $W$ acknowledgements. Each replica first appends to a write-ahead log for durability, then applies the mutation to an in-memory table later flushed to immutable sorted files. If a replica is down, the coordinator may store a hint — a note that this mutation belongs to the absent node — and replay it when the node returns; this is hinted handoff, bounded in time because hints are not a substitute for real replication. On reads, the coordinator queries $R$ replicas, compares versions, returns the newest, and asynchronously repairs stale replicas it noticed; this is read repair. Periodic anti-entropy repair compares Merkle trees between replicas to catch divergence that reads never touched.

Conflicts are inevitable when two coordinators write the same key concurrently on different sides of a partition. Cassandra resolves them with last-write-wins using timestamps, which is simple but can silently discard a concurrent update and depends on clock behaviour. Dynamo-style systems can instead return sibling versions with vector clocks or version vectors, pushing merge logic to the application, which preserves information but complicates clients. Gossip protocols spread membership and load information epidemically: each node periodically exchanges state with a few peers, so knowledge of a failure reaches the whole cluster in roughly logarithmic rounds without a central registry.

## Diagram

```text
Client ----> any node = coordinator for this request
                    |
        hash(key) -> ring position -> replicas {A, B, C}, N=3
                    |
        +-----------+-----------+
        v           v           v
      Node A      Node B      Node C (down)
      WAL+apply   WAL+apply   hint stored by coordinator
        ack         ack
                    |
        W=2 reached -> reply success to client
        hint replayed to C when gossip says C is back
Read: query R=2 replicas, newest version wins,
      stale replica repaired in background
```

## Worked example

Consider a hypothetical user-profile store with replication factor $N = 3$, quorum reads and writes ($R = W = 2$), 30 nodes, and 60,000 writes per second plus 120,000 reads per second at peak. Each write is stored on 3 replicas, so the cluster performs 180,000 replica-writes per second, about 6,000 per node per second. Each quorum read contacts 2 replicas, so 240,000 replica-reads per second, about 8,000 per node. If a profile averages 2 kilobytes, logical data of, say, 300 gigabytes becomes 900 gigabytes stored, about 30 gigabytes per node before compaction overhead. These are labelled hypothetical figures, but they show the planning method: multiply by replication, divide by nodes, then check disk, network and compaction headroom.

Availability arithmetic is equally instructive. If each replica is independently available 99 per cent of the time, a quorum write needing any 2 of 3 succeeds with probability $3 \times 0.99^2 \times 0.01 + 0.99^3 \approx 0.9997$, roughly 99.97 per cent, better than a single node. The independence assumption is optimistic — racks, power and deployments correlate failures — which is why replica placement spreads copies across racks and availability zones. Latency is set by the second-fastest of three replicas rather than the slowest, so quorum operations also trim tail latency compared with waiting for all replicas.

## Comparisons & trade-offs

| Design | Write path | Consistency | Availability during partition | Operational character |
|---|---|---|---|---|
| Masterless, quorum (Cassandra/DynamoDB) | Any node coordinates | Tunable; eventual to quorum | High; both sides may write | No leader failover; repair and compaction to manage |
| Primary-replica (typical SQL) | One primary per partition | Strong on primary | Writes stop until failover | Simple reasoning; failover and hot primaries |
| Consensus group (Raft/Paxos) | Leader serialises log | Linearisable | Minority side unavailable | Strong guarantees; leader bottleneck per group |
| Single-node with backups | One node | Strong | Poor | Simplest; only for small data |

## Failure modes & traps

Last-write-wins with skewed clocks can resurrect deleted data or discard the genuinely later write; deletes therefore write tombstones that must be retained until repair confirms every replica saw them, and purging tombstones too early brings deleted rows back. Hinted handoff is time-bounded, so a node down longer than the hint window returns stale and depends on repair; clusters that skip regular anti-entropy repair accumulate silent divergence. Hot partitions are another classic: a celebrity key or a badly chosen partition key concentrates traffic on few replicas while the rest idle, and no amount of adding nodes fixes a single hot key.

## Interview follow-ups

**1. Why does $R + W > N$ matter?**
It forces every read quorum to intersect every write quorum, so at least one replica in the read set holds the latest acknowledged write. Without it, a read can miss a completed write entirely.

**2. What does the coordinator actually do?**
It hashes the key, finds the replica set on the ring, forwards the operation, waits for the required acknowledgements, reconciles versions on reads, triggers read repair and stores hints for down replicas. Any node can play this role per request.

**3. Hinted handoff versus read repair versus anti-entropy?**
Hints replay writes a down node missed, for a bounded window. Read repair fixes stale replicas noticed during reads. Anti-entropy repair proactively compares replicas, typically with Merkle trees, to fix divergence nobody read.

**4. Last-write-wins or sibling versions?**
Last-write-wins is simple and automatic but can lose concurrent updates and depends on clocks. Siblings with version vectors preserve conflicts for the application to merge, suiting carts and collaborative data at higher client complexity.

**5. How would you build a minimal version from scratch?**
A write-ahead log plus in-memory table per node, a hash ring with virtual nodes, gossip membership, quorum reads and writes with version comparison, hints and a repair process. Then discuss what you omitted: compaction, tombstone handling, rack awareness and backpressure.

## Mastery check

- Derive quorum availability for $N = 3$, $R = W = 2$ and explain why correlated failures weaken the calculation.
- Trace a write and a read through a coordinator, naming where the write-ahead log, hints and read repair appear.
- Give a workload where masterless design is the wrong choice and name the alternative with reasons.
- Explain tombstones and why deleting data in a replicated, eventually consistent store is harder than writing it.

## Sources

- rahulch07, building a distributed key-value store, Parts 0–6 post — [source post](https://www.linkedin.com/posts/rahulch07_keyvaluestore-systemdesign-distributedsystems-activity-7484464559576150016--WK1)

---
title: Consistent hashing and virtual nodes
group: 3 · Load balancing & traffic
order: 45
---

# Consistent hashing and virtual nodes

## Definition

Consistent hashing maps both keys and nodes onto a hash ring (a circular hash space, commonly 2^32 or 2^64 positions); a key belongs to the first node encountered clockwise from the key's hash. When a node joins or leaves, only keys in the affected arcs move — roughly 1/n of the keyspace for n nodes — instead of nearly all keys remapping as they would under hash(key) mod n. Virtual nodes (vnodes) place each physical node at many ring positions, smoothing the load distribution and making heterogeneous capacities expressible as vnode counts.

## Intuition

Imagine houses around a circular street, each responsible for deliveries to addresses after the previous house. A new house built between two others only takes over deliveries on its stretch; nobody else's route changes. Modulo hashing is the opposite: renumbering every house on the street whenever one is added. The ring metaphor also shows the weakness — if houses cluster on one side, some stretches are huge — which is exactly what virtual nodes fix by giving each owner many small stretches scattered around the circle.

## Diagram

```text
Hash ring (0 .. 2^32):
              Node A vnodes
           . - - - - - .
        /   key k ->     \
   Node C               Node B
        \   clockwise    /
           ' - - - - - '
Key -> first vnode clockwise. Node joins/leaves: only its arcs move.
```

## How it works / Formal theory

Balance quality depends on vnode count. With one position per node, arc sizes vary wildly (the largest arc can hold several times the average load). With v vnodes per node, the relative standard deviation of load falls roughly as 1/sqrt(v): more vnodes typically keep imbalance within a few percent (legacy Cassandra used 256 tokens/node; current Cassandra defaults to `num_tokens: 16` with token allocation — [Cassandra configuration docs](https://cassandra.apache.org/doc/4.0/cassandra/configuration/cass_yaml_file.html)), at the cost of larger routing tables and more ranges to stream during rebalancing. Bounded-load variants (Google's consistent hashing with bounded loads) cap each node's share at (1+ε) times average and spill keys to the next node clockwise, trading strict key-to-node affinity for a hard imbalance bound.

Replication and failure handling build naturally on the ring: a key's replicas are the next R distinct physical nodes clockwise, so replica sets are determined by ring position and every client computes them independently without a coordinator. When a node dies, its arcs' keys fall to successors, which suddenly carry extra load — capacity planning must assume the survivors absorb a dead peer's share, and vnodes spread that extra load across many nodes rather than dumping it on one successor. Hash function choice matters: use a fast, well-distributed hash (MurmurHash, xxHash, SHA-1 truncated in original Dynamo) and hash keys with enough entropy; sequential or low-entropy keys need the hash to avalanche properly.

Membership changes are the operational core. Adding a node requires streaming the ranges it now owns from current holders while continuing to serve reads/writes, then flipping ownership — systems do this with token-range handoff states and read-repair during transition. Removing a node gracefully streams its data out first; ungraceful loss relies on replicas. The ring itself must be disseminated consistently (gossip, a config service, or ZooKeeper/etcd), because two clients with different ring views will route the same key to different owners.

```text
keys moved on membership change ≈ K / n   (vs ≈ K x (n-1)/n for mod-n)
load std-dev relative ≈ 1 / sqrt(vnodes_per_node)
replicas(key) = next R distinct physical nodes clockwise from hash(key)
```

```text
hash ring (0 .. 2^32)
      A1          B1
   D2    key k ──▶ C1 (owner), replicas: next distinct nodes
      C2          A2        (A,B,C,D each own many vnode arcs)
```

## Worked example

Hypothetical: a cache cluster holds 600 million keys across 60 nodes, 10 million per node. Under mod-60 hashing, adding one node remaps about 60/61 ≈ 98% of keys — effectively a cold cache and a thundering herd on the database. With consistent hashing and 150 vnodes per node, adding the 61st node moves roughly 1/61 ≈ 1.6% of keys, about 10 million keys or, at 1 KB average, 10 GB streamed to the new node, which at a throttled 200 MB/s takes under a minute of transfer spread across donors. Expected per-node load imbalance with 150 vnodes is a few percent, so provisioning for the hottest node at 1.1× average is reasonable in this hypothetical.

## Comparisons & trade-offs

| Scheme | Keys moved on resize | Balance | Affinity | Notes |
|---|---|---|---|---|
| hash mod n | ~all | Good | Yes | Catastrophic on membership change |
| Consistent hashing, 1 vnode | ~1/n | Poor | Yes | Arc-size variance dominates |
| Consistent hashing, many vnodes | ~1/n | Good | Yes | Bigger tables, more ranges to stream |
| Bounded-load CH | ~1/n plus spill | Capped at (1+ε)×avg | Mostly | Spilled keys need lookup care |
| Rendezvous hashing | ~1/n | Good | Yes | O(n) per lookup without optimisation |

## Failure modes & traps

- Too few vnodes, then blaming the hash function for imbalance that is really arc-size variance.
- Counting vnodes of the same physical node as distinct replicas, so one machine failure loses multiple 'replicas'.
- Clients holding stale ring views during membership change and writing the same key to two owners; versioning and read repair must cover the transition.
- Assuming the successor can absorb a dead node's full share without headroom planning — failure is when load peaks.
- Using a weak hash on structured keys (timestamps, sequential IDs) so ring positions cluster.

## Interview follow-ups

**Q: Why not just use hash mod n with a fixed large n?**

That is essentially pre-partitioning into fixed shards and assigning shards to nodes — a valid alternative (used by many databases) where shard count is chosen upfront and rebalancing moves whole shards. Consistent hashing achieves similar movement bounds without fixing shard granularity in advance.

**Q: How many vnodes per node?**

Enough that imbalance is within your headroom: 100–200 is common, giving low-single-digit percent deviation. More vnodes cost memory, gossip size, and streaming granularity; fewer cost balance.

**Q: What happens to reads during node addition?**

The new node streams its ranges while old owners keep serving; reads may check both during handoff, or ownership flips per range only after streaming completes. Correctness needs versioning to reconcile writes that landed on either side.

**Q: How does bounded-load consistent hashing help?**

It caps any node at (1+ε) of average load by spilling excess keys clockwise, protecting against hot arcs and skewed key popularity that vnodes alone cannot fix.

**Q: Consistent hashing for load balancing vs data placement — same thing?**

Same mechanism, different goal: for stateless backends it buys connection/key affinity with minimal remapping; for storage it determines ownership and replica sets. Affinity uses can tolerate spill; storage cannot.

## Deep dive — derivations, edge cases and decision rules

The movement bound follows from arc ownership. Place $n$ nodes on a unit ring and add one more; the new node claims arcs totalling an expected $1/(n+1)$ of the ring, and only keys in those arcs change owner, because every other key's clockwise successor is unchanged. Removal is symmetric: the departing node's arcs, an expected $1/n$ of the ring, pass to their successors. Contrast modulo hashing, where changing the divisor changes the residue of almost every key. The expectation hides variance, and variance is what virtual nodes control. If each physical node owns $v$ arcs whose sizes behave roughly like independent exponential spacings, the coefficient of variation of its total share falls approximately as $1/\sqrt{v}$, which is why going from 1 to 100 vnodes transforms balance while going from 400 to 500 barely matters.

$$E[\text{fraction moved}] \approx \frac{1}{n+1}, \qquad \frac{\sigma_{share}}{\mu_{share}} \approx \frac{1}{\sqrt{v}}$$

Balance in key count is not balance in load. Request rate per key is usually skewed, so a node can own an average share of the keyspace and still be hot because a popular key landed in its arcs. Bounded-load consistent hashing addresses this by capping each node at $(1+\varepsilon)$ times average load and forwarding excess requests clockwise; the cost is that a key no longer has a single deterministic home under load, so caches must tolerate the same key being served, and possibly stored, by a spillover node. Replication interacts with vnode placement too: the next $R$ distinct physical nodes clockwise must also be distinct failure domains, otherwise two replicas can share a rack or availability zone while appearing independent on the ring.

**Hypothetical sensitivity analysis.** Consider 120 nodes, 2.4 billion keys, and 20 million requests per second. Adding 12 nodes for a capacity expansion moves an expected $12/132 \approx 9\%$ of keys, about 216 million keys; at 500 bytes average that is roughly 108 GB of streaming, which at an aggregate throttled 2 GB/s takes under a minute of transfer but far longer once compaction and read-repair during handoff are included. Balance sensitivity to vnode count is easy to tabulate: $v=16$ gives a share standard deviation near 25% by the $1/\sqrt{v}$ approximation, $v=100$ near 10%, and $v=400$ near 5%, while routing-table size and the number of ranges to stream grow linearly in $v$. If the hottest 0.1% of keys attract 20% of requests, none of those vnode counts fixes request imbalance, and the design needs bounded loads, hot-key replication, or request coalescing instead. The decision variable is therefore not vnode count alone but which imbalance — keyspace, storage, or request rate — is actually binding.

Edge cases arise during transitions. Two clients with different ring views route the same key to different owners, so writes need versioning and reads may need to consult both old and new owners until handoff completes. A node that flaps in and out of membership triggers repeated streaming of its arcs, which can cost more than the failure it represents; damping and graceful decommission states exist for this reason. Hash quality matters at the margins: hashing sequential IDs with a weak function, or hashing node names that differ only in a suffix without enough avalanche, clusters ring positions. Finally, successor overload after a death is concentrated by arc structure, and vnodes spread it only if the dead node's arcs have many distinct successors.

Decision rules: pick vnode count from the imbalance your headroom tolerates, using $v \approx 1/\text{CV}^2$ as a starting estimate, then measure actual share distribution rather than trusting the approximation. Provision successors for absorbing a peer's arcs at peak, not at average load. Add bounded loads or hot-key handling when request skew, not keyspace share, drives the hottest node. Treat ring-view dissemination and handoff states as part of the algorithm's correctness, and rehearse node addition and ungraceful loss at production key counts before depending on the $1/n$ movement claim.

### Sources

- [Consistent Hashing with Bounded Loads (arXiv:1608.01350)](https://arxiv.org/abs/1608.01350)
- [Dynamo: Amazon's Highly Available Key-value Store (SOSP 2007)](https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf)

## Cheat sheet

- Ring ownership: key → first node clockwise; membership change moves ~1/n of keys.
- Vnodes (~100–200/node) smooth balance; deviation ≈ 1/sqrt(v).
- Replicas = next R distinct physical nodes; skip same-host vnodes.
- Ring view consistency across clients is part of the design (gossip/config service).
- Plan headroom for successors absorbing a dead node's arcs.

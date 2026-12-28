---
title: Consistent hashing for data placement
group: 5 · Databases
order: 99
---
# Consistent hashing for data placement

> 5.2 Replication & partitioning · Priority P0
## Definition

Consistent hashing maps both nodes and keys onto a hash ring (a circular keyspace, e.g. 0 to 2^128), assigning each key to the first node encountered clockwise from the key's position. Its defining property: when a node joins or leaves, only keys in the affected arcs move — roughly 1/N of the keyspace — instead of nearly all keys remapping as with hash-modulo-N. With virtual nodes (each physical node owning many ring positions) and replication to the next distinct nodes clockwise, it is the data-placement backbone of Dynamo-style stores (Cassandra, Riak, DynamoDB's original design) and of distributed caches.

## Intuition

Modulo hashing is numbering seats and reassigning everyone when a chair is added: almost every key's `hash mod N` changes, so caches empty and data stampedes to new homes. Consistent hashing is a round table where each person owns the arc of table in front of them; when someone sits down, only neighbours shuffle their plates to make room, and when someone leaves, their arc passes to the next person. Everyone else's place is untouched. Virtual nodes fix the unfairness of one big arc per person: each person sits in many small spots around the table, so arcs average out and a departure spreads its load across many successors instead of dumping it on one neighbour.

## Diagram

```text
Hash ring: nodes + keys on circle; key -> next node clockwise
  Add node: takes arcs from neighbours only (~1/N keys move)
  Vnodes: many tokens per node smooth load (Cassandra default now 16,
  legacy 256); replicas = next distinct nodes clockwise
```

## How it works

**Ring mechanics.** Hash node identifiers and keys with the same function (MD5/SHA/murmur in various systems) into the ring space. Key ownership: walk clockwise from hash(key) to the first node token; that node is primary. Replication factor RF: the next RF−1 distinct physical nodes clockwise hold replicas, giving a preference list per key. Reads/writes contact quorums of that list. Because ownership is determined by position, any node/client with the ring membership can route a key without a central directory.

**Virtual nodes (vnodes).** Each physical node claims many tokens (legacy Cassandra used 256 tokens/node; current Cassandra defaults to `num_tokens: 16` plus token allocation — [Cassandra configuration docs](https://cassandra.apache.org/doc/4.0/cassandra/configuration/cass_yaml_file.html)). Benefits: load balance by law of large numbers (arc sizes average out), heterogeneous node capacities via token counts, and failure load spreading — a dead node's arcs pass to many different successors. Costs: more metadata, and repair/streaming complexity when nodes join (data streams from many sources).

**Membership and failure handling.** Nodes gossip ring membership and health. When a node is down, hinted handoff stores its writes on another node with a hint for later delivery; sloppy quorums let writes proceed to the next healthy nodes. Read repair and anti-entropy (Merkle-tree comparison) fix replicas that missed writes. These mechanisms exist because the ring assumes churn: nodes joining, leaving, and failing are normal events, not exceptions.

```
ownership(key): first token clockwise from hash(key)
preference list: next RF distinct physical nodes clockwise
node joins: takes over arcs before its tokens  -> ~1/(N+1) of keys move
node leaves: its arcs pass to successors       -> ~1/N of keys move
vs hash mod N: ~ (N-1)/N of keys remap on any membership change
```

**Balance caveats.** Consistent hashing balances keyspace, not traffic: a hot key still lands on one node (celebrity problem unchanged), and skewed key popularity makes arc load uneven despite even arcs. Bounded-load variants (Google's consistent hashing with bounded loads) spill keys to the next node when one exceeds average load by a factor. Token assignment can also be optimised (deterministic token allocation) to even out ownership precisely.

**Cache application.** In distributed caches (memcached client hashing, Ketama), consistent hashing minimises cache invalidation on node changes: adding a cache node remaps only ~1/(N+1) of keys, so hit ratio dips slightly instead of collapsing — the original motivating use case at Akamai.

## Worked example (hypothetical)

Hypothetical: a session store on 20 cache nodes, 2 million keys, 95% hit ratio. With modulo hashing, adding a 21st node remaps ~95% of keys: hit ratio craters toward ~5% initially, and the database absorbs a refill storm of nearly the full read rate. With consistent hashing and 150 vnodes per node, adding the node moves ~1/21 ≈ 4.8% of keys; hit ratio dips to roughly 90% and recovers as moved keys refill. Same hardware change, radically different blast radius. For a Dynamo-style store with RF=3, the joining node also streams replica data for arcs it now co-owns, throttled to avoid saturating the cluster, while quorum reads/writes continue throughout. The numbers to quote: fraction moved ≈ 1/(N+1) versus ≈ N/(N+1) for modulo.

## Comparisons & trade-offs

| Scheme | Keys moved on node add | Balance | Routing state | Notes |
|---|---|---|---|---|
| Hash mod N | ~(N−1)/N... nearly all | Even for uniform keys | Just N | Catastrophic remapping |
| Consistent hashing | ~1/(N+1) | Needs vnodes to even out | Ring membership | Dynamo/cache standard |
| Virtual buckets | Reassigned buckets only | Controllable | Bucket→node map | Fixed bucket count upfront |
| Range partitioning | Split range only | Skew-prone | Range table | Ordered scans preserved |
| Directory lookup | Per-entry control | Fully controllable | Lookup service | Critical-path dependency |

## Failure modes & traps

- **Too few vnodes:** arc sizes vary wildly, some nodes hold 2x others' data/load.
- **Hot key on one arc:** ring balance is about keyspace, not popularity; salting/caching still needed.
- **Replica placement ignoring racks/AZs:** preference list nodes must be failure-domain aware, or one rack loss takes all replicas of an arc.
- **Membership inconsistency:** nodes disagreeing on the ring route keys differently during churn; gossip convergence and versioned membership matter.
- **Streaming storms on join:** a new node pulling its arcs unthrottled saturates donors; rate-limit bootstrap.
- **Assuming movement-free:** 1/(N+1) of a huge dataset is still a lot of bytes; plan bandwidth and time.

## Interview follow-ups

**Q: What problem does consistent hashing solve?** A: Minimising key remapping when nodes join/leave — ~1/N move instead of nearly all with modulo hashing — critical for caches and elastic stores.

**Q: Why virtual nodes?** A: Many small arcs per node average out load, spread failure impact across successors, and allow capacity-weighted placement.

**Q: How does replication work on the ring?** A: A key's preference list is the next RF distinct physical nodes clockwise; quorums of that list serve reads/writes.

**Q: Does consistent hashing fix hot keys?** A: No — it balances keyspace ownership, not per-key traffic; hot keys need caching, salting, or bounded-load spillover.

**Q: Consistent hashing vs virtual buckets?** A: Both bound movement; buckets use a fixed partition count with an explicit assignment map, the ring derives ownership from token positions and membership.

## Deep dive — derivations, edge cases and decision rules

Consistent hashing's guarantees come from order statistics on the ring. Place $N$ nodes with one token each uniformly on a unit circle; the arc lengths follow a Dirichlet distribution, each arc having mean $1/N$ and standard deviation about $1/N$ — that is, a coefficient of variation near 1, so the largest arc is typically several times the mean and load is badly unbalanced with single tokens. Virtual nodes fix this by averaging: with $v$ tokens per node, a node's total share is the sum of $v$ arcs, its relative standard deviation falls roughly as $1/\sqrt{v}$, so $v = 100$ brings imbalance to about 10% and $v = 256$ to about 6%, at the cost of more ring metadata and more streaming sources on join. Movement on membership change is equally derivable: a joining node claims arcs totalling expected fraction $1/(N+1)$ of the ring, taken from many existing nodes when vnodes are used, versus modulo hashing where a key keeps its node only if $\text{hash} \bmod N = \text{hash} \bmod (N+1)$, which happens for roughly $1/(N+1)$ of keys — so about $N/(N+1)$ move. With replication factor $RF$ each node stores about $RF/N$ of the dataset; failure shifts arcs to successors already holding replicas, concentrating write load until streaming completes.

$$\text{share CV} \approx \frac{1}{\sqrt{v}}, \qquad \text{keys moved on join} \approx \frac{1}{N+1}, \qquad \text{storage per node} \approx \frac{RF}{N} \times D$$

**Second worked example (hypothetical).** Consider a distributed rate-limiter store, unlike the session cache above: 12 nodes, $RF = 3$, 600 GB of counter data, each node holding about $3/12 \times 600 = 150$ GB. The cluster must grow to 16 nodes before a traffic event. Each joining node ultimately holds $3/16 \times 600 = 112.5$ GB, and total data streamed cluster-wide is roughly the new nodes' holdings, about 450 GB. At a throttled streaming rate of 200 MB/s aggregate per joining node, one node needs $112{,}500/200 \approx 560$ s, under 10 minutes, if donors are not saturated; but donors also serve production traffic, so throttling to 50 MB/s stretches bootstrap to about 37 minutes — plan the growth window accordingly. With $v = 16$, share CV is about 25% and capacity planning on the fullest node wastes roughly a quarter of the cluster; $v = 128$ wastes under a tenth. The counter workload adds a twist: rate-limit keys are hot by design (one API key can be 5% of traffic), and consistent hashing places that key's replicas on specific nodes regardless of vnodes, so per-key salting or local aggregation is still required — ring balance does not imply traffic balance.

**Edge cases and failure analysis.** Ring membership disagreement during churn routes the same key to different preference lists from different coordinators, producing writes that anti-entropy must later reconcile; versioned membership and gossip convergence time bound the window but never eliminate it. Token allocation that ignores failure domains can place all $RF$ replicas of an arc in one rack or availability zone, so a single rack loss makes that arc unavailable despite $RF = 3$ — placement must be topology-aware, skipping tokens in already-used domains. Heterogeneous hardware breaks the equal-share assumption: a node with half the disk should claim about half the tokens, and forgetting this when adding larger nodes leaves old nodes full while new ones idle. A weak hash of sequential keys clusters them on the ring; verify key distribution empirically.

**Decision rules.** Use at least roughly 100 vnodes per node (or a token-allocation algorithm achieving equivalent balance) when data per node is large, accepting $v = 16$–$32$ only with deterministic token allocation that evens ownership explicitly. Plan capacity on the fullest node's projected share, keeping it under about 70% of disk so re-replication after a failure fits without emergency expansion. Always place replicas across at least $RF$ failure domains, and verify with a placement audit rather than assuming the ring did it. Throttle bootstrap streaming so donor nodes stay under roughly 70% I/O utilisation, and estimate join time as bytes-to-stream divided by throttled rate before promising an elasticity timeline. Choose consistent hashing over virtual buckets when membership churn is frequent and no central directory is desired; choose buckets when you want explicit, auditable placement control and a fixed partition count. In both cases, handle hot keys separately — salting, caching, or bounded-load spill with $\epsilon$ around 0.25 — because placement balance never solves popularity skew.

### Sources

- [Apache Cassandra documentation: Dynamo architecture](https://cassandra.apache.org/doc/latest/cassandra/architecture/dynamo.html)
- [Amazon DynamoDB Developer Guide: How It Works](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/HowItWorks.html)

## Cheat sheet

- Ring ownership: first token clockwise; replicas are next distinct nodes.
- Membership change moves ~1/N of keys, not ~all — the whole point.
- Vnodes (100+) for balance and failure spreading; place replicas across failure domains.
- Balances keyspace, not hot-key traffic; pair with caching/salting.

---
title: Erasure coding vs replication
group: 8 · Storage & files
order: 167
---
# Erasure coding vs replication

## Definition
Replication stores N complete copies of data on different nodes; any one copy serves reads and survives N−1 failures. Erasure coding (EC) splits data into k data fragments plus m parity fragments (k+m total, e.g. Reed–Solomon RS(10,4)); any k of the k+m fragments reconstruct the original, tolerating m failures at a storage overhead of (k+m)/k instead of N×.

## Intuition
Replication is photocopying a document three times: simple, fast to read, triple the paper. Erasure coding is tearing a document into strips with mathematical redundancy so any 10 of 14 strips rebuild it: far less paper for the same failure tolerance, but rebuilding requires gathering and computing, and small updates are painful because parity must be recomputed.

## Diagram

```
Replication x3:  [Copy A] [Copy B] [Copy C]        overhead 3.0x, lose 2
RS(k=8,m=2):     [d1..d8][p1][p2]  any 8 rebuild  overhead 1.25x, lose 2
```

## How it works / Formal theory
Reed–Solomon coding over Galois fields generates parity as linear combinations of data fragments; decoding solves the linear system from any k survivors. Durability comparisons must count independent failure domains: fragments on the same rack or availability zone fail together, so placement spreads fragments across racks/zones.

```
replication overhead = N                (3x for 3 copies, tolerates 2 failures)
EC overhead          = (k+m)/k          (RS(10,4): 1.4x, tolerates 4 failures)
rebuild traffic: replication copies 1x data size;
                 EC reads k fragments to rebuild 1 -> k x fragment size
```

That rebuild amplification is EC's hidden cost: reconstructing one lost fragment of size S reads k×S bytes across the network. Repair bandwidth, not just capacity, decides durability in practice because the window of vulnerability lasts until repair completes. Local reconstruction codes (LRC, used by Azure Storage) add local parities so single-fragment repair reads only a small group. EC suits large, immutable, cold-ish objects (S3, HDFS EC, Ceph, Backblaze Vaults); replication suits small, hot, frequently updated data where read latency and simple repair matter. Many systems tier: replicate hot data, erasure-code it as it cools. CPU cost of encode/decode is real but modern SIMD Reed–Solomon runs at GB/s per core.

## Worked example
Hypothetical: store 10 PB of media with tolerance for 2 simultaneous failures. Three-way replication needs 30 PB raw. RS(8,2) needs 10 × 10/8 = 12.5 PB and tolerates any 2 fragment losses — saving 17.5 PB of disks. RS(10,4) needs 14 PB and tolerates 4 losses, far more durable than 3× replication for less than half the raw capacity. The catch appears on repair: losing a node holding 200 TB of fragments, replication repair reads 200 TB total; EC repair with k=10 reads up to 2 PB across the cluster to rebuild those fragments. If repair bandwidth is capped at 100 GB/s aggregate to protect foreground traffic, EC repair takes ~5.5 hours versus ~33 minutes — during which further failures eat the parity margin. Placement across zones and prioritised repair of under-replicated stripes manage this risk.

A useful mental model is mean time to data loss: it rises steeply with the number of simultaneous failures tolerated, but falls as repair slows and as failures correlate. That is why two systems with the same (k,m) can have very different real durability — the one that detects loss quickly, repairs aggressively, and spreads fragments across independent power and network domains wins. Quoting overhead without repair behaviour is an incomplete durability argument.

## Comparisons & trade-offs

| Aspect | Replication (3×) | Erasure coding RS(10,4) |
|---|---|---|
| Storage overhead | 3.0× | 1.4× |
| Failures tolerated | 2 copies | Any 4 fragments |
| Read latency | One copy, nearest | Assemble fragments (or read data frags) |
| Small updates | Rewrite copies | Recompute parity; read-modify-write |
| Repair traffic | 1× lost data | ~k× lost fragment size |
| CPU | Negligible | Encode/decode compute |
| Fits | Hot, small, mutable | Large, immutable, cold/warm |

## Failure modes & traps
- Counting fragments instead of failure domains: 14 fragments in one zone is one zone failure from data loss.
- Ignoring repair bandwidth: durability models assume prompt repair; slow repair stretches vulnerability.
- EC on small objects: fragment metadata and minimum fragment sizes erase the overhead advantage; pack small objects first.
- Correlated failures (same firmware, same power domain) violating independence assumptions in durability maths.
- Read-modify-write amplification when EC stripes are partially updated.
- Degraded reads during node loss fanning out to k nodes and spiking tail latency.

## Interview follow-ups
**Q1: Why does S3 use EC but a database uses replication?** S3 objects are large and immutable, capacity cost dominates. Databases do small random updates and need low-latency reads and fast, simple repair.
**Q2: RS(6,3) vs 3× replication durability?** Both tolerate failures, but RS(6,3) tolerates any 3 fragment losses at 1.5× overhead versus 2 losses at 3× — EC wins on paper if fragments span failure domains and repair is prompt.
**Q3: What is the main EC operational risk?** Repair traffic amplification and time-to-repair; mitigate with LRCs, repair prioritisation, and bandwidth headroom.
**Q4: When would you switch a dataset from replication to EC?** As it cools and becomes immutable: age-based tiering from replicated hot tier to EC cold tier.

## Cheat sheet
- EC overhead (k+m)/k; tolerates m losses; any k fragments rebuild.
- RS(10,4): 1.4× overhead, 4 failures. 3× replication: 3×, 2 failures.
- Repair reads ~k× fragment size — bandwidth is the hidden cost.
- Spread fragments across racks/zones; failure domains matter more than counts.
- EC for large immutable data; replication for hot mutable data.
- LRC adds local parity to cut single-fragment repair cost.

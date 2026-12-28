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

## Deep dive — derivations, edge cases and decision rules

### Durability as a race between failure and repair

The durability of an RS$(k,m)$ stripe is governed less by $m$ alone than by how quickly lost fragments are rebuilt. Model node failures as Poisson with rate $\lambda$ per node and repair of a lost fragment taking mean time $T_r$. Data loss needs $m+1$ failures within one stripe before repair restores redundancy; roughly, the annual loss probability per stripe scales as $\binom{k+m}{m+1} (\lambda T_r)^{m+1}$-ish terms, which is why halving repair time can beat adding a parity fragment: $T_r$ enters raised to the power $m+1$.

$$P_{\text{loss}} \propto \binom{k+m}{m+1} (\lambda T_r)^{m+1}, \qquad \text{overhead} = \frac{k+m}{k}$$

Replication obeys the same shape with $N-1$ in the exponent but repairs by copying one fragment, so its $T_r$ is smaller for equal bandwidth. This is the quantitative core of the trade-off: EC buys a larger exponent cheaply in capacity, but its repair reads $k$ fragments per lost fragment, inflating $T_r$ under bandwidth contention exactly when many stripes need repair after a node or rack loss.

Placement converts nominal $m$ into effective $m$. If fragments share failure domains, the tolerable number of domain failures is what counts: RS$(10,4)$ spread as 7+7 across two zones tolerates one zone loss only if the surviving 7 fragments still number at least $k=10$ — they do not, so that layout loses data on a single zone failure despite $m=4$.

### Second worked example (hypothetical)

Hypothetical: an analytics platform stores 600 TB of immutable columnar files, read in large scans, written once. Three-way replication needs 1,800 TB raw. RS$(12,4)$ needs $600 \times 16/12 = 800$ TB and tolerates any 4 fragment losses; RS$(6,3)$ needs 900 TB and tolerates 3. At a hypothetical \$15/TB-month fully loaded, RS$(12,4)$ saves about \$15,000/month against replication. Now price repair: losing a node with 40 TB of fragments requires reading $12 \times 40 = 480$ TB for RS$(12,4)$ versus 40 TB for replication. With 20 GB/s of aggregate repair bandwidth reserved, EC repair takes about 6.7 hours; replication about 33 minutes. Sensitivity: if foreground scans leave only 5 GB/s, EC repair stretches to roughly 27 hours, during which a second node failure is plausible across a large fleet and the stripe margin thins to $m=2$ for affected stripes. RS$(6,3)$ halves repair reads to 240 TB while costing 100 TB more capacity — about \$1,500/month to halve the vulnerability window. Many operators pick exactly that middle point, or add local parity, because the durability equation rewards repair speed exponentially.

### Edge cases and failure analysis

Degraded reads are the user-visible failure: with one fragment missing, every read of that stripe fans out to $k$ nodes and reconstructs, so tail latency becomes the $k$-th order statistic of node latencies and a single slow node stalls the stripe; hedged requests and reading data fragments preferentially mitigate this. Small objects break EC economics because minimum fragment sizes and per-fragment metadata dominate; production systems pack small objects into larger blobs before encoding, adding a compaction layer. Partial updates force read-modify-write of parity — updating one data fragment requires recomputing $m$ parities, reading old data and parity first — so mutable workloads either replicate or use log-structured layouts that only ever write full stripes. Correlated failure through shared firmware, power, or a bad deploy invalidates independence assumptions in every durability formula; the defence is domain-aware placement plus scrubbing that detects silent corruption via checksums before it combines with node loss.

### Decision rules

Use EC when objects or packed blobs exceed a few megabytes, are immutable or append-only, and capacity cost dominates. Keep $k$ moderate — 6 to 12 — unless repair bandwidth is provably abundant, because repair reads scale with $k$. Guarantee no failure domain holds more than $m$ fragments of a stripe. Budget repair bandwidth explicitly and alert on time-to-repair, not just fragment counts. Replicate hot, small, or frequently updated data, and tier to EC as data cools and freezes.

### Sources

- [Ceph documentation](https://docs.ceph.com/)
- [Apache Hadoop documentation](https://hadoop.apache.org/docs/stable/)

## Cheat sheet
- EC overhead (k+m)/k; tolerates m losses; any k fragments rebuild.
- RS(10,4): 1.4× overhead, 4 failures. 3× replication: 3×, 2 failures.
- Repair reads ~k× fragment size — bandwidth is the hidden cost.
- Spread fragments across racks/zones; failure domains matter more than counts.
- EC for large immutable data; replication for hot mutable data.
- LRC adds local parity to cut single-fragment repair cost.

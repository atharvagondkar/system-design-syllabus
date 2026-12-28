---
title: Distributed file systems (HDFS/GFS model)
group: 8 · Storage & files
order: 175
---
# Distributed file systems (HDFS/GFS model)

## Definition
A distributed file system presents one filesystem namespace over data striped across many machines, with a metadata service tracking file-to-block mappings and data nodes storing replicated blocks. The GFS/HDFS model: a single master (NameNode) holds all metadata in memory, files are split into large blocks (64–256 MB), each block replicated (default 3×) across data nodes, optimised for large sequential reads/writes and append-mostly workloads rather than random small writes.

## Intuition
GFS was designed for Google's reality in 2003: huge files, sequential scans, commodity hardware failing constantly, and applications that could tolerate relaxed consistency. Rather than fight those constraints with POSIX perfection, it embraced them — big blocks to amortise metadata, replication for fault tolerance, a single master for simplicity, and leases to coordinate appends. HDFS copied the model for Hadoop. Object storage has since taken much of this territory, but the model explains a generation of big-data systems.

## Diagram

```
[Client] --> [NameNode: file -> block locations]   (metadata in RAM)
    |                                                   
    +-- pipeline --> [DataNode1] --> [DataNode2] --> [DataNode3]  (3x)
```

## How it works / Formal theory
Write path: client asks NameNode to create file, receives block locations; data pipelines through replica nodes (client → DN1 → DN2 → DN3) so the client uploads once. Read path: client fetches block locations from NameNode, reads directly from the nearest replica. The NameNode's memory bounds scale: each block/file/inode costs roughly 150–300 bytes of heap, so 100 million blocks need tens of GB of NameNode RAM — the famous small-files problem. High availability pairs an active/standby NameNode with a quorum journal (QJM) sharing edit logs. Consistency: writes are not immediately visible to all readers until close; record append (GFS) guarantees atomic append of a record but may duplicate or pad on retry, pushing dedupe to applications. Rack-aware placement puts replicas across racks to survive rack failure while keeping one replica local for bandwidth.

```
metadata memory ≈ (files + blocks) x ~200 bytes
throughput: sequential, parallel across blocks/nodes; random small IO is poor
replication 3x: tolerates 2 node losses per block; re-replication on failure
```

Erasure coding in HDFS 3.x (RS(6,3) etc.) cuts overhead for cold data. Federation splits namespace across multiple NameNodes. Modern lakehouse architectures often replace HDFS with object storage plus a table format, keeping compute stateless.

## Worked example
Hypothetical: a cluster stores 5 PB of logs as 256 MB blocks: about 20 million blocks. At 3× replication, raw capacity is 15 PB. NameNode metadata: 20M blocks + file inodes; if files average 1 GB (4 blocks), 5M files, total objects 25M × 200 bytes ≈ 5 GB heap — comfortable. If instead files average 1 MB (small-files anti-pattern), 5 billion files/blocks need ~1 TB of NameNode heap: impossible. Hence ingestion compacts small files into large ones. A data node with 200 TB fails; re-replication copies 200 TB from surviving replicas across the cluster, throttled to protect foreground scans, taking hours — during which blocks on that node run at 2 replicas.

Data locality was the original performance argument: schedule compute on nodes already holding the blocks, moving computation instead of terabytes. In cloud environments with fast networks and object storage, locality matters less than elasticity, which is why the balance shifted. On-premises clusters with constrained networking still feel the locality benefit, and understanding it explains many Hadoop-era design choices that look strange today.

Security and multi-tenancy were retrofitted: Kerberos authentication, HDFS ACLs, and encryption zones arrived after the core design. That history is a general lesson — systems designed for a trusted single-tenant cluster acquire painful complexity when shared, and new designs should price authentication, authorisation, and isolation in from the start rather than bolting them on.

## Comparisons & trade-offs

| Aspect | HDFS/GFS model | Object storage | POSIX distributed FS (CephFS/Lustre) |
|---|---|---|---|
| Namespace | Single master metadata | Flat keys, partitioned metadata | Distributed metadata servers |
| File size sweet spot | Large (100 MB+) | Any, whole-object | Any, POSIX semantics |
| Writes | Append/sequential | Replace whole object | Random in-place |
| Consistency | Relaxed until close | Strong read-after-write (modern) | Strong-ish, locking costs |
| Scale limit | NameNode memory | Effectively unbounded | Metadata servers |
| Fits | Batch analytics on-prem | Cloud lakes, media | HPC, shared POSIX |

## Failure modes & traps
- Small files exhausting NameNode memory long before disk capacity.
- Single NameNode as availability bottleneck without HA journal quorum.
- Re-replication storms after rack failure saturating network and slowing jobs.
- Treating HDFS like POSIX: random writes, renames at scale, and low-latency small reads disappoint.
- Replication factor 3 assumed durable across correlated failures (rack/power) without rack-aware placement.
- Keeping HDFS for new cloud workloads where object storage + lakehouse is cheaper and simpler.

## Interview follow-ups
**Q1: Why large blocks?** Amortise per-block metadata and seek costs, enable sequential throughput; the trade is poor small-file efficiency.
**Q2: How does HDFS survive NameNode failure?** Active/standby with quorum journal edit logs and automatic failover; metadata is checkpointed (fsimage) plus edit replay.
**Q3: HDFS vs S3 for a data lake today?** S3: decoupled compute/storage, no NameNode limit, cheaper ops. HDFS: data locality with on-prem compute, append semantics. Cloud default is object storage.
**Q4: What breaks first at 10× scale?** NameNode memory/ops from file+block count, then re-replication bandwidth.

## Deep dive — derivations, edge cases and decision rules

The GFS/HDFS design follows from three quantitative constraints. First, metadata: if each file and block costs $m \approx 200$ bytes of NameNode heap, a namespace of $N$ objects needs $N \cdot m$ bytes, and since heap beyond roughly 100 GB brings garbage-collection pauses that stall the whole filesystem, the practical ceiling is a few hundred million objects regardless of disk capacity. Block size $B$ therefore sets the minimum file size for efficiency: a file of size $s \ll B$ still costs a full block entry, so metadata per stored byte is $m/s$, exploding as files shrink. Second, write throughput: pipelining replicas means the client uploads each byte once and data nodes forward it, so aggregate write bandwidth scales with node count, but the slowest node in a pipeline throttles the whole block write, making tail latency a property of the worst of three nodes. Third, durability: with replication factor 3 and independent node failure rate $\lambda$, the probability that all three replicas of a block die within a repair window $w$ scales, for the second and third failures after the first, as

$$P_{loss} \propto (\lambda w)^2$$
 which is why repair speed, not just replica count, determines data-loss probability. Rack awareness changes the independence assumption: placing replicas in two racks means a rack failure removes at most two copies, converting a correlated event into a survivable one.

Hypothetical second example: a genomics institute stores 800 TB of sequencing runs on HDFS with 128 MB blocks and replication 3, so raw capacity is 2.4 PB and block count is about 6.25 million — metadata near 1.3 GB, trivial. The problem is the analysis output: each pipeline run emits 200,000 small report files averaging 40 KB, and 500 runs a year add 100 million files holding only 4 TB. Those files add roughly $100\mathrm{M} \times 2 \times 200$ bytes $\approx 40$ GB of NameNode heap (file plus block entries), dwarfing the sequencing data's metadata, and NameNode restart replaying the edit log slows accordingly. Sensitivity: raising block size to 256 MB does nothing for the small files; the fix is a compaction step packing reports into sequence files or moving reports to object storage, cutting metadata by over 95% while losing nothing, since reports are read whole. Meanwhile a single data node holding 300 TB raw fails: re-replication must copy 300 TB, and throttled to 2 GB/s aggregate to protect foreground jobs it takes about 42 hours, during which affected blocks sit at two replicas — the window in the durability formula above.

Edge cases follow from relaxed semantics. A reader opening a file still being written sees only flushed blocks, so consumers must wait for close or use a marker file convention. Renames are cheap in the namespace but a rename-heavy workload serialises on the NameNode's single lock, capping metadata operations around tens of thousands per second. Record append with retries can duplicate records, so exactly-once ingestion needs application-level dedupe keys. Balancing is another trap: adding nodes does not move existing blocks automatically at full speed, so a cluster can report free space while old nodes are full and hot. Erasure coding (RS(6,3), overhead 1.5× instead of 3×) halves raw capacity for cold data but reconstruction reads six fragments, so a degraded read during node failure is far more expensive than with replication.

Decision rules: keep average file size at or above block size; alert when files under 1 MB exceed 10% of namespace count. Size NameNode heap for object count, not bytes, and keep projected metadata under 50% of heap at 24-month growth. Use replication 3 for hot data, erasure coding only for data read rarely and written once. Throttle re-replication to protect foreground latency but alarm if estimated repair time exceeds 24 hours. For new cloud deployments, default to object storage plus a table format unless append semantics or on-prem data locality is a hard requirement.

### Sources
- [Apache Hadoop HDFS architecture guide](https://hadoop.apache.org/docs/stable/hadoop-project-dist/hadoop-hdfs/HdfsDesign.html)
- [The Google File System paper](https://research.google/pubs/the-google-file-system/)## Cheat sheet
- NameNode holds all metadata in RAM; blocks 64–256 MB, replicated 3×.
- Client reads/writes data nodes directly; master only for metadata.
- Small files are the classic killer: ~200 bytes metadata per file/block.
- Rack-aware replica placement; re-replication after node loss.
- Relaxed consistency, append-mostly; not POSIX.
- Object storage + lakehouse has largely superseded it in cloud.

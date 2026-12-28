---
title: ZooKeeper/etcd/Consul: coordination services
group: 6 · Distributed systems theory
order: 128
---
# ZooKeeper/etcd/Consul: coordination services

> 6.2 Consensus & coordination · Priority P1

## Definition

Coordination services — ZooKeeper, etcd and Consul — provide a small, strongly consistent, highly available store for metadata that distributed systems use to agree: leader election, configuration, service discovery, distributed locks and membership. They replicate a modest dataset (megabytes to a few gigabytes) with consensus (ZAB, Raft, Raft respectively), expose watches for change notification, and offer ephemeral/lease-based keys that vanish when a client session dies. They are the control plane, never the data plane.

## Intuition

Every distributed system needs somewhere to put the few facts everyone must agree on: who leads, what the configuration is, which nodes are alive. Building that agreement repeatedly is error-prone, so coordination services factor it out: a tiny replicated log with linearizable writes, watches, and sessions. The data is small and changes slowly; the value is the guarantees. Putting bulk application data there inverts the design and collapses under write throughput and dataset limits.

## Diagram

```text
Clients --> ZooKeeper / etcd / Consul (Raft/ZAB quorum, small data)
  leader election | config | service discovery | locks/leases
  watches: notify on change; linearizable reads/writes
Keep data tiny: etcd default quota 2 GB; ZK znode ~1 MB max practical.
```

## How it works / Formal theory

ZooKeeper: hierarchical znodes, ephemeral nodes tied to sessions, sequential nodes for ordering, one-shot watches, reads possibly stale from followers unless `sync` is called; writes go through the leader (ZAB). etcd: flat key-value with MVCC revisions, leases, range watches with resume-from-revision, linearizable reads via Raft ReadIndex or serializable (possibly stale) reads; the backbone of Kubernetes. Consul: service discovery and health checking first, KV store second, gossip (Serf) for membership plus Raft for consistency, multi-datacentre federation built in.

```
Typical cluster: 3 or 5 nodes, tolerates 1 or 2 failures
Write latency: leader + majority fsync, ~1-10 ms intra-DC
Dataset guidance: etcd default storage quota 2 GB ([etcd limits](https://etcd.io/docs/v3.2/dev-guide/limit/)); ZooKeeper znode data just under 1 MB by default (`jute.maxbuffer` — [ZooKeeper admin guide](https://zookeeper.apache.org/doc/r3.5.10/zookeeperAdmin.html))
Watch semantics: ZooKeeper one-shot (re-register); etcd streaming with revision resume
```

Sessions/leases are the failure-detection mechanism: a client that stops heartbeating loses its ephemeral nodes/lease keys after the TTL, which watchers observe as death. Session timeout trades detection speed against false positives during pauses.

## Worked example (hypothetical)

Hypothetical: a job scheduler with 50 workers uses etcd for leader election and assignment. Candidates campaign on a lease-backed key; the winner leads with a 10-second lease renewed every 3 seconds. When the leader's host dies, the lease expires within 10 seconds, watchers fire, and a new leader is elected — total failover under ~11 seconds. Workers register themselves under lease keys; a dead worker's key vanishes, triggering reassignment of its jobs. Configuration (batch sizes, feature flags) lives in etcd keys watched by all workers, propagating in well under a second. Data volume: thousands of small keys, a few writes/sec — exactly the envelope. The jobs' actual payloads and results live in a database and object storage, not etcd.

## Comparisons & trade-offs

| Aspect | ZooKeeper | etcd | Consul |
| --- | --- | --- | --- |
| Model | Hierarchical znodes | Flat KV, MVCC revisions | KV + service catalogue |
| Consensus | ZAB | Raft | Raft + Serf gossip |
| Watches | One-shot, re-register | Streaming, resume by revision | Blocking queries |
| Ephemerals | Session znodes | Leases | Sessions + health checks |
| Strength | Battle-tested coordination recipes | Kubernetes-native, clean API | Discovery/health, multi-DC |
| Read consistency | Follower reads may lag; sync for freshness | Linearizable or serializable choice | Consistent or stale modes |

## Failure modes & traps

- Storing application data or high-write-volume state; quotas and leader throughput will bite.
- Watch storms: thousands of clients watching one key, all firing on change (herd effect) — use predecessor watches or jitter.
- Session timeouts too short, causing false death declarations during GC pauses and election churn.
- Assuming follower reads are fresh; ZooKeeper and serializable etcd reads can lag the leader.
- Running the coordination cluster across regions with high RTT, making every write pay inter-region latency; prefer per-region clusters with federation where needed.

## Interview follow-ups

**Q: Why not use a regular database for coordination?** A: You need linearizable compare-and-swap, watches and session-based ephemerals with consensus failover; bolting those onto a database reimplements a coordination service badly.

**Q: etcd vs ZooKeeper today?** A: etcd for new cloud-native work (Kubernetes ecosystem, MVCC watches); ZooKeeper where the ecosystem (Kafka legacy, Hadoop, HBase) already depends on it.

**Q: How does leader election work on etcd?** A: Campaign for a lease-backed key with a transaction (create if absent); watch for deletion/expiry to trigger the next election; use revision as fencing token.

**Q: What breaks first at scale?** A: Watch fan-out and write throughput on the leader; shard coordination domains or move data-plane state out.

**Q: Consul's differentiator?** A: Integrated service discovery, health checking and multi-datacentre federation; KV coordination is secondary.

Sizing and placement deserve explicit decisions: dedicated nodes or co-located, SSD-backed storage for the write-ahead log, and failure-domain spread so one rack or zone loss keeps a majority. Backups and disaster recovery for the coordination store itself are often forgotten — losing etcd state can mean losing Kubernetes cluster state, so snapshot schedules and restore drills belong in the design. The coordination service is small, but everything else's correctness leans on it, which argues for conservative operations.

## Deep dive — derivations, edge cases and decision rules

### Why small data is a structural requirement, not a preference

Coordination services replicate through a single consensus log, so their throughput ceiling is set by one leader's ability to append, fsync, and replicate entries. Write latency decomposes as leader fsync plus majority acknowledgement: roughly one disk sync (0.1–1 ms on SSD) plus one round trip to the majority-th fastest follower. Throughput follows from batching: if the leader groups $b$ writes per log entry and sustains $r$ entries per second, it serves $b \cdot r$ writes per second, which is how etcd reaches tens of thousands of small writes per second despite fsyncing every entry. Dataset size enters through snapshots and recovery: a follower that falls behind receives a snapshot of size $S$, and at transfer bandwidth $B$ it needs $S/B$ seconds before it can vote usefully again; with $S = 2$ GB and $B = 100$ MB/sec that is 20 seconds of reduced redundancy, while $S = 200$ MB costs 2 seconds. Watch fan-out multiplies similarly: a key watched by $W$ clients generates $W$ notifications per change, so configuration keys watched by 10,000 workers turn one update into 10,000 deliveries, each of which may trigger downstream work.

$$
\text{write latency} \approx t_{\text{fsync}} + t_{\text{majority ack}}, \qquad \text{throughput} \approx b \cdot r, \qquad \text{follower recovery} \approx \frac{S}{B}
$$

### Second worked example (hypothetical): watch storm versus sharded coordination

Hypothetical: 8,000 workers watch a single etcd key holding a feature-flag bundle, updated 20 times per day. Each update fans out to 8,000 watchers; if each worker then re-reads a 50 KB configuration payload, one flag flip generates 400 MB of reads within seconds — a self-inflicted thundering herd against the very service meant to coordinate calmly. Sensitivity: embedding the payload in the watched key's value removes the re-reads but makes every watch notification 50 KB, so the fan-out itself moves 400 MB from the etcd leader's network interface. Jittered reaction — workers delay applying changes by a uniform random 0–30 seconds — spreads the same load to about 13 MB/sec, trivial for the cluster, at the cost of flags taking up to 30 seconds to fully propagate. Contrast a ZooKeeper deployment for the same job: one-shot watches must be re-registered after each firing, so 8,000 workers re-registering simultaneously create a write-like burst on the ensemble, and a missed re-registration window can lose an intermediate update unless the worker re-reads state after re-registering.

### Edge cases and failure analysis

Quota exhaustion is the hard edge: etcd's default 2 GB backend quota, once exceeded, puts the cluster into a maintenance state rejecting writes until compaction and defragmentation, which can freeze every dependent control plane at once. Compaction debt is the slow version — MVCC history retained for watch resume grows the backend until compaction runs, so revision retention must be configured, not assumed. Session and lease expiry during a coordination-cluster partition is ambiguous by design: clients that cannot renew lose ephemerals even though they are alive, and watchers act on their apparent death. Clock and timeout misconfiguration causes flapping membership that cascades into election churn in every dependent system.

### Decision rules

Keep coordination data in the megabytes-to-low-gigabytes range and writes in the low thousands per second per cluster; move anything larger to a database and store only pointers or epochs in the coordination service. Run 3 nodes normally, 5 when maintenance plus a failure must overlap, on SSD-backed dedicated nodes spread across failure domains, and avoid stretching one cluster across regions with round trips above roughly 10 ms — federate per region instead, as Consul's multi-datacentre model does. Set session/lease TTLs at least 3 times the renewal interval and above p99.9 client pause; 10-second leases renewed every 3 seconds are a sane starting point. Budget watch fan-out explicitly: above about 1,000 watchers on one key, add jittered application of changes, shard keys, or insert a distribution tier. Configure MVCC compaction, monitor backend size against quota with alerts at 50% and 75%, and drill snapshot restore quarterly.

### Sources

- [etcd documentation](https://etcd.io/docs/)
- [Apache ZooKeeper documentation](https://zookeeper.apache.org/doc/current/)## Cheat sheet

- Small strongly-consistent metadata: election, config, discovery, locks. Not bulk data.
- ZooKeeper: znodes, sessions, one-shot watches, ZAB. etcd: MVCC KV, leases, Raft. Consul: discovery + Raft/Serf.
- 3/5-node clusters; writes ~ms; dataset GB-scale maximum.
- Ephemerals/leases = failure detection; timeout trades speed vs false positives.
- Beware watch herds and stale follower reads.

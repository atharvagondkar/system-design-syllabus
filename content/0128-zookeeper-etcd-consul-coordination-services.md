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

## Cheat sheet

- Small strongly-consistent metadata: election, config, discovery, locks. Not bulk data.
- ZooKeeper: znodes, sessions, one-shot watches, ZAB. etcd: MVCC KV, leases, Raft. Consul: discovery + Raft/Serf.
- 3/5-node clusters; writes ~ms; dataset GB-scale maximum.
- Ephemerals/leases = failure detection; timeout trades speed vs false positives.
- Beware watch herds and stale follower reads.

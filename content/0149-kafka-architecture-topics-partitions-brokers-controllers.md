---
title: Kafka architecture: topics, partitions, brokers, controllers
group: 7 · Async & streaming
order: 149
---
# Kafka architecture: topics, partitions, brokers, controllers

> 7.2 Kafka & stream processing · Priority P0

## Definition

Apache Kafka is a distributed event-streaming platform built on partitioned, replicated, append-only logs. **Topics** are named streams split into **partitions**, each an ordered sequence of records on a broker, replicated across brokers with one leader per partition. **Brokers** store partitions and serve reads/writes. **Controllers** (KRaft mode: a Raft-based quorum of controller nodes; ZooKeeper mode was removed in Kafka 4.0 — [Kafka 4.0 upgrade docs](https://kafka.apache.org/40/getting-started/upgrade/)) manage cluster metadata, leader election and partition assignment. Producers append to partition leaders; consumers normally read from leaders (rack-aware follower fetching exists in supported versions) tracking offsets.

## Intuition

Kafka's core idea is that a log is the right abstraction for event data: appends are sequential and fast, reads are sequential and cache-friendly, retention decouples producers from consumers, and offsets make consumption resumable and replayable. Partitioning is the scaling unit — parallelism, ordering scope and throughput ceiling all follow from partition count and key choice. Everything else (replication, ISR, consumer groups) is machinery to keep those logs durable and available.

## Diagram

```text
Producers --key hash--> Topic partitions P0 P1 P2 ... (append-only logs)
                           | leader per partition, replicas (ISR)
                           v
                        Brokers (store + serve)   KRaft controllers:
Consumers <--fetch offset-- partitions            metadata Raft quorum
Kafka 4.0+: KRaft only, ZooKeeper removed. Partition = parallelism unit.
```

## How it works / Formal theory

Record flow: producer chooses partition by key hash (or round-robin/sticky for keyless), batches records, sends to partition leader; leader appends to its log segment, followers replicate; producer ack depends on acks setting and ISR. Segments roll by size/time; indexes map offsets and timestamps to file positions; page cache serves most reads. KRaft controllers maintain metadata log (topics, partitions, configs, leader elections) via Raft among typically 3–5 controller nodes, optionally combined with broker roles in small clusters.

```
Partition count sizing: throughput need / per-partition throughput;
  also >= max consumer parallelism desired; too many partitions -> metadata,
  file handles, leader-election time on broker failure
Ordering: within partition only. Key choice = ordering + distribution decision.
Replication factor 3 standard; min.insync.replicas=2 with acks=all for durability
Broker failure: controller elects new leaders for its partitions from ISR
```

Storage: log segments on disk, retention by time/size or compaction; tiered storage offloads old segments to object storage in newer Kafka.

## Worked example (hypothetical)

Hypothetical: an events platform ingesting 500,000 records/sec at 1 KB each = 500 MB/sec. Assume, hypothetically, a broker sustains roughly 100–200 MB/sec of produce throughput with replication on suitable hardware (disk/network/message-size dependent — benchmark), so provision at least 6–10 brokers for headroom and failure tolerance. Topic with 100 partitions across 10 brokers: each broker leads ~10 partitions, consumers parallelise up to 100 per group. Replication factor 3 triples storage/network: 500 MB/sec ingest becomes ~1.5 GB/sec of replication traffic cluster-wide. Retention 7 days at 500 MB/sec ≈ 300 TB logical, 900 TB with replication before compression; compression (lz4/zstd, often 3–5x on JSON) and tiered storage become economic necessities, not optimisations.

## Comparisons & trade-offs

| Aspect | Kafka | RabbitMQ | Kinesis |
| --- | --- | --- | --- |
| Model | Partitioned retained log | Queues/exchanges, ack-delete | Partitioned shards, retained |
| Ordering | Per partition | Per queue caveats | Per shard |
| Replay | Offset reset within retention | No (consumed = gone) | Sequence number within retention |
| Throughput | Very high, batching | Moderate per queue | Per-shard limits, managed |
| Operations | Self-managed or Confluent/MSK | Self-managed | Fully managed AWS |
| Fits | Event backbone, streaming | Task queues, routing | AWS-native streaming |

## Failure modes & traps

- Too few partitions capping consumer parallelism and throughput; too many causing slow leader election and metadata bloat.
- Hot partitions from skewed keys saturating one broker while others idle.
- Replication factor 1 or min.insync.replicas=1 silently sacrificing durability.
- Retention shorter than consumer outage/replay needs.
- Treating Kafka as a database: no per-record updates/deletes except via compaction semantics.

## Interview follow-ups

**Q: How choose partition count?** A: From throughput per partition, consumer parallelism needs, and growth headroom, balanced against metadata/election overhead.

**Q: KRaft vs ZooKeeper?** A: KRaft embeds Raft-based metadata quorum in Kafka, removing ZooKeeper operations and scaling metadata better.

**Q: What happens when a broker dies?** A: Controller elects new partition leaders from ISR; producers/consumers refresh metadata and continue; under-replicated partitions alert.

**Q: Key choice consequences?** A: Defines ordering scope and load distribution; high-cardinality keys spread load, skewed keys create hot partitions.

**Q: Kafka vs queue for tasks?** A: Kafka lacks per-message ack/visibility semantics; poison messages block partitions — queues fit task distribution better.

Capacity planning must include failure headroom: losing one broker shifts its partition leaders and replication load onto survivors, so clusters run comfortably below saturation in steady state — many operators target 50–70% utilisation. Rack/zone awareness spreads replicas across failure domains so one zone loss keeps ISR intact. Monitoring centres on under-replicated partitions, ISR shrink/expand events, request latency percentiles, disk usage per broker, and controller election stability. Kafka's performance depends heavily on page cache and sequential disk I/O, so co-locating latency-sensitive random-I/O workloads on broker disks undermines the design assumptions.

Producer and consumer client configuration is part of architecture, not tuning trivia: batching, linger, compression, fetch sizes and session timeouts decide whether the cluster's theoretical throughput is reachable and how failures manifest. Defaults rarely match production intent.

Metadata scale is the quiet constraint in large clusters: hundreds of thousands of partitions stress controller failover, client metadata refresh and rebalance times. Partition count per broker should be budgeted explicitly, and topic creation governed, rather than discovered as a limit during an incident.

## Cheat sheet

- Topic → partitions → replicated append-only logs, one leader per partition.
- KRaft controllers (Raft) manage metadata and elections.
- Partition count = parallelism and ordering scope; key choice is critical.
- RF=3, min.insync.replicas=2, acks=all is the durable standard.

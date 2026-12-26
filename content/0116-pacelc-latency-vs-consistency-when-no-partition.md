---
title: PACELC: latency vs consistency when no partition
group: 6 · Distributed systems theory
order: 116
---
# PACELC: latency vs consistency when no partition

> 6.1 Consistency & CAP · Priority P1

## Definition

PACELC (Abadi, 2010) extends CAP: **if** there is a **P**artition, trade **A**vailability against **C**onsistency; **E**lse, trade **L**atency against **C**onsistency. Systems get a pair label such as PA/EL (available under partition, low-latency otherwise) or PC/EC (consistent in both regimes, paying latency). The else-branch matters most day to day: partitions are rare, but the latency–consistency trade-off is paid on every request.

## Intuition

Keeping replicas perfectly in step requires coordination before answering — checking with peers that you hold the latest value — costing at least one network round trip: sub-millisecond in a rack, tens of milliseconds across regions. Skipping the check gives fast local reads that may be stale. CAP never mentions this everyday cost, so two "CP" systems can feel entirely different: one answers locally with bounded staleness, the other waits for a cross-region quorum on each read.

## Diagram

```text
Partition? --yes--> C vs A choice (CAP)
    |
    no: Latency vs Consistency choice (PACELC 'ELC')
PA/EL: Cassandra/Dynamo defaults   PC/EC: Spanner, etcd
Labels describe defaults; tunable stores choose per operation.
```

## How it works / Formal theory

Classic placements: Dynamo, Cassandra and Riak default to PA/EL; HBase and MongoDB with majority read concern lean PC/EC; Spanner is PC/EC, using Paxos quorums plus TrueTime commit-wait; PNUTS (a historical Yahoo system) was PC/EL, consistent under partition but latency-optimised normally via per-record mastership and asynchronous cross-region replication.

```
Strongly consistent cross-region operation latency floor:
  >= 1 quorum round trip
  us-east <-> eu-west RTT ~70-90 ms  =>  EC writes cannot beat ~70 ms
  EL local read ~1-5 ms; staleness = replication lag (usually <1 s, unbounded in failure)
```

Two refinements: EL systems can offer strong reads per request (Cassandra QUORUM, DynamoDB strongly consistent read) at higher latency, so PACELC labels describe defaults, and tunable stores let each operation choose. And EC needs only a quorum, not all replicas: placing 2 of 3 replicas near the writer avoids the slowest link.

PACELC also clarifies design reviews that CAP leaves muddy. When a team proposes synchronous cross-region replication "for consistency", PACELC forces the follow-up: you have chosen EC, so every write pays the inter-region round trip — is the p99 budget compatible, and what happens to write availability when that link degrades but has not cleanly partitioned? Conversely, an EL design must state its staleness distribution and what user-visible anomalies follow, plus the mechanism (version tokens, read repair, bounded staleness) that keeps those anomalies inside product tolerance. The framework turns an abstract preference into two measurable commitments: behaviour during partitions, and latency-versus-freshness on every ordinary request.

Placement is the main lever for softening the else-branch. Quorum systems need not span oceans: three replicas in nearby regions give EC behaviour with single-digit-millisecond round trips while still surviving a regional failure, at the cost of correlated-failure exposure. Similarly, EL systems can shrink staleness with faster replication pipelines rather than coordination. The mature answer rarely picks a corner of the PACELC square for everything; it assigns classes per data type and uses placement, caching and session guarantees to move each workload's effective operating point.

## Worked example (hypothetical)

Hypothetical: profile reads, 50,000/sec across three regions. EL local reads: p50 3 ms, replication lag p99 800 ms; a changed avatar may lag under a second — acceptable. EC quorum reads: p50 75 ms. By Little's law (L = λW), in-flight concurrency rises from 50,000 × 0.003 = 150 to 50,000 × 0.075 = 3,750 requests — 25x more threads/connections for the same throughput. For a checkout balance check at 200/sec, the same 75 ms is irrelevant and correctness dominates. Classify per workload, not per company.

## Comparisons & trade-offs

| Class | Partition | Normal | Typical systems |
| --- | --- | --- | --- |
| PA/EL | Available | Fast, possibly stale | Cassandra, DynamoDB eventual |
| PC/EC | Consistent | Quorum latency | Spanner, etcd, HBase |
| PC/EL | Consistent | Fast local, async elsewhere | PNUTS-style, single-master multi-region |
| PA/EC | Available | Strong when connected | Rare — pays latency, still diverges |

## Failure modes & traps

- Citing CAP for a latency argument; CAP has no latency term.
- Assuming EC means synchronous replication to every region; quorum placement usually avoids the slowest link.
- Treating EL staleness as bounded by the usual lag; it is unbounded during failures unless monitored and enforced.
- Labelling a tunable store with one class when operations differ.
- Missing cheap fixes: EL plus session stickiness or version tokens restores read-your-writes.

## Interview follow-ups

**Q: Why is PA/EC rare?** A: If you already pay quorum latency normally, surrendering consistency in partitions buys little.

**Q: How does Spanner keep EC latency acceptable?** A: Per-shard Paxos groups placed so quorum RTT is intra-/near-region, plus a few-ms TrueTime commit wait; genuinely cross-region writes still pay inter-region RTT.

**Q: p99 reads under 10 ms globally, but no stale price at checkout?** A: Split paths: EL cached catalogue reads, EC quorum check only at low-volume checkout.

**Q: Does EL violate CAP?** A: No — CAP constrains partition behaviour; EL is the no-partition latency choice.

**Q: How prove EL staleness is safe?** A: Monitor replication-lag percentiles and sampled stale-read rate against a stated staleness budget.

A useful habit is to annotate architecture diagrams with PACELC classes per data flow rather than per box. The same database may serve PA/EL catalogue reads, PC/EC checkout writes and session-consistent profile reads; the diagram should show which path pays quorum latency and which accepts staleness. That annotation also guides alerting: EL paths need replication-lag alerts, EC paths need quorum-latency and minority-side error alerts, and confusing the two produces dashboards that look healthy while the actual guarantee is being violated.

## Cheat sheet

- Partition → A vs C; Else → L vs C.
- PA/EL: Cassandra/Dynamo defaults. PC/EC: Spanner, etcd. PC/EL: PNUTS.
- EC latency floor ≈ quorum RTT (~70–90 ms transatlantic).
- Added latency becomes concurrency: L = λW.

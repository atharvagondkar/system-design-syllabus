---
title: Vertical vs horizontal scaling
group: 2 · Fundamentals
order: 35
---
# Vertical vs horizontal scaling

> 2.2 Performance concepts · Priority P0

## Definition

**Vertical scaling (scale up)** adds resources to one machine: more CPU, RAM, faster disks, bigger network. **Horizontal scaling (scale out)** adds machines and distributes load across them. Vertical scaling preserves single-node simplicity (no distribution, no partitioning) until hardware limits or cost curves bite; horizontal scaling removes the ceiling at the price of coordination, partitioning and partial failure.

## Intuition

The first scaling decision in every design is how far a single node takes you. Modern servers are large — dozens of cores, hundreds of GB RAM, NVMe storage — so many systems that candidates reflexively shard would run comfortably on one well-chosen primary with replicas. Scaling out prematurely buys distributed-systems problems (consistency, rebalancing, hot partitions) before the load justifies them. Scaling up too long buys a cliff: the largest instance is finite, expensive per unit, and a single point of failure.

## Diagram

```text
Vertical:   [small box] -> [bigger box] -> [biggest box]  (ceiling, SPOF)
Horizontal: [box][box][box] --add--> [box][box][box][box][box]
            needs LB + stateless tier or partitioned state
```

## How it works / Formal theory

Cost curves: vertical cost grows super-linearly at the top end (largest instances carry premium pricing, and the next step may not exist). Horizontal cost grows roughly linearly with load plus coordination overhead and operational complexity.

```text
single-node ceilings (order of magnitude, hypothetical):
  CPU: 64-128+ cores; RAM: 0.5-4 TB; NVMe: 10s of TB, ~1M IOPS
  network: 25-100 Gbps; DB writes: 10k-100k simple txns/s
beyond these, or for availability, distribution is mandatory
```

What scales which way:

```text
stateless app tier     horizontal trivially (LB + replicas)
read-heavy DB          vertical helps; replicas/cache horizontalise reads
write-heavy DB         vertical until ceiling; then partition (hard)
cache                  horizontal via consistent hashing
storage volume         horizontal (object storage, distributed FS)
single hot key         neither - key splitting/aggregation required
```

Availability forces horizontal regardless of load: one node, however large, is a single point of failure; multi-AZ redundancy is horizontal scaling for reliability. Conversely, some workloads resist horizontalising: strongly consistent global transactions, large in-memory graphs, single-writer ledgers — vertical headroom plus careful design may be the honest answer with stated ceilings.

Migration path discipline: design so scale-out remains possible later — partition-friendly keys, stateless tiers, no cross-entity transactions that assume one node — without paying distribution costs today.

## Worked example (hypothetical)

Hypothetical SaaS: 200k users, 3k QPS peak, DB 800 GB, writes 400/s. Vertical: one large primary (32 cores, 256 GB RAM) with synchronous standby and read replica handles this at ~30% utilisation; operationally simple, strong consistency free. Sharding into 16 partitions now would add cross-shard query pain for zero load benefit.

Growth scenario 20x: 60k QPS, writes 8k/s, DB 16 TB. Reads horizontalise via cache+replicas; writes approach primary ceiling; storage exceeds comfortable single-node backup/restore times. Plan: partition by tenant_id (natural isolation, queries are per-tenant), move analytics to columnar store, keep per-tenant transactions local. The trigger metrics are stated in advance: primary CPU >70% sustained, write latency p99 rising, restore time exceeding RTO.

```text
now:   LB -> app fleet -> primary (large) + standby + replica
20x:   LB -> app fleet -> cache -> tenant-partitioned DB shards
       analytics -> columnar store (off primary)
```

## Comparisons & trade-offs

| Dimension | Vertical | Horizontal |
|---|---|---|
| Simplicity | Single node, no distribution | Partitioning, coordination |
| Ceiling | Hardware max, cost premium | Fleet size, coordination limits |
| Availability | SPOF without standby | Redundancy inherent |
| Consistency | Strong, local transactions | Cross-node consistency costly |
| Elasticity | Resize = restart/migrate | Add/remove nodes gradually |
| Failure blast radius | Whole system | Fraction of capacity/data |

## Failure modes & traps

- **Premature sharding**: distributed complexity at 1% of single-node capacity.
- **Vertical cliff blindness**: no plan when largest instance is reached; migration under duress.
- **Horizontalising a hot key**: more nodes, same serial bottleneck.
- **Ignoring restore time**: huge single node whose backup restore exceeds RTO.
- **Cost-curve surprise**: top-end instances priced super-linearly; compare per-unit.

## Interview follow-ups

**Q: When do you shard the database?**
A: When write throughput, storage or restore time exceeds single-node ceilings despite vertical headroom and read offloading — with trigger metrics.

**Q: Scale up or out for the app tier?**
A: Out, almost always: stateless, LB-friendly, availability benefits.

**Q: Biggest single-node database you would run?**
A: Terabytes with fast NVMe and tested restore; beyond that partitioning or managed distributed stores.

**Q: Horizontal scaling failure modes?**
A: Partial failure, hot partitions, rebalancing storms, cross-shard queries, coordination overhead.

**Q: How to keep scale-out possible later?**
A: Tenant/user-aligned keys, stateless services, avoid global transactions, event stream seams.

## Deeper mechanics

Cloud economics complicate the classic curve in useful ways. Managed distributed databases rent horizontal scaling as a service, converting sharding expertise into per-request pricing; the trade becomes unit cost and lock-in versus operational burden, and at moderate scale the managed option often wins honestly. Serverless compute horizontalises stateless tiers to near-zero idle cost, shifting the bottleneck to downstream stateful tiers and cold-start latency. Vertical scaling also has a modern form: larger instances with local NVMe and high network bandwidth make single-node analytics and caching surprisingly capable, and in-memory databases exploit RAM prices to keep working sets resident. The decision framework remains stable across these shifts: estimate load, compare against single-node ceilings with headroom, price both paths including operations, check availability requirements, and preserve a migration path. Candidates who present horizontal scaling as inherently more sophisticated, without the load arithmetic, usually have the causality backwards — distribution is a cost paid when physics or availability demands it.

## Cheat sheet

- Scale up: simplicity, strong consistency, finite ceiling, SPOF.
- Scale out: linear capacity + redundancy, coordination/partition costs.
- Modern nodes are big; exhaust vertical + replicas/cache before sharding.
- Availability alone forces some horizontal redundancy.
- State trigger metrics for the scale-out migration in advance.

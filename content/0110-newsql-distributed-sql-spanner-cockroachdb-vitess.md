---
title: NewSQL / distributed SQL (Spanner, CockroachDB, Vitess)
group: 5 · Databases
order: 110
---
# NewSQL / distributed SQL (Spanner, CockroachDB, Vitess)

> 5.3 Database types & specialised stores · Priority P1
## Definition

NewSQL / distributed SQL databases provide relational SQL and ACID transactions across a cluster of nodes, scaling writes horizontally while preserving strong consistency — the combination classic NoSQL traded away. Google Spanner, CockroachDB, YugabyteDB, and TiDB implement this via sharded ranges/tablets, each replicated with consensus (Raft/Paxos); Vitess takes a different route, sharding MySQL behind a proxy layer with a SQL interface. The category answers "SQL at scale" at the cost of distributed-transaction latency, operational complexity, and careful data-placement design.

## Intuition

Single-node SQL is one ledger book: consistent, transactional, but one book has finite pages and one writer's speed. Classic sharding tears the book into volumes by customer, losing cross-volume transactions. Distributed SQL keeps many volumes but adds a coordination protocol so a transaction spanning volumes still commits atomically and reads see a consistent snapshot — like librarians who must agree, by majority vote, before any entry is final. The voting is the cost: every write waits for consensus across replicas, and cross-region votes travel at light speed, which physics refuses to negotiate.

## Diagram

```text
SQL layer --> ranges/tablets by PK, each Raft/Paxos-replicated
  Spanner: Paxos groups + TrueTime commit-wait, strict serializability
  CockroachDB: Raft ranges (512 MiB default max), HLC, serializable
  Vitess: sharded MySQL + VTGate routing (not consensus per shard)
```

## How it works

**Architecture.** Data is split into ranges/tablets by primary key (Spanner splits, CockroachDB ranges, default `range_max_bytes` 512 MiB — [CockroachDB replication-zone docs](https://docs.cockroachlabs.com/docs/v26.3/configure-replication-zones), TiKV regions), each range replicated (typically 3–5 replicas) via Raft/Paxos with a leaseholder/leader serving reads/writes. A SQL layer parses, plans, and distributes queries: single-range queries execute locally; multi-range queries scatter with distributed execution (CockroachDB DistSQL, TiDB coprocessor pushdown). Range splits/merges rebalance automatically as data grows or hot spots form.

**Distributed transactions.** Two-phase commit over ranges, with timestamps for snapshot isolation/serializability: Spanner uses TrueTime (GPS/atomic-clock bounded uncertainty) to assign commit timestamps guaranteeing external consistency (linearizability) globally; CockroachDB uses hybrid logical clocks and serializable isolation with transaction retries; TiDB uses Percolator-style timestamps from a timestamp oracle. Write latency includes consensus RTT to replica quorum — same-region ~ms, cross-region tens to hundreds of ms — so data placement (which ranges live near which users) is a first-order design decision.

```
write path: SQL layer -> range leaseholder -> Raft replicate to quorum -> commit
single-range txn: 1 consensus round
multi-range txn: 2PC across ranges + timestamp assignment
cross-region quorum: latency floor = inter-region RTT (physics)
```

**Vitess contrast.** Vitess shards MySQL: keyspaces split into shards, each a MySQL primary with replicas, VTTablet proxies and VTGate routing SQL, rewriting queries, and managing scatter-gather. Transactions are atomic within a shard; cross-shard transactions are best-effort/2PC with caveats. It preserves MySQL compatibility and operational familiarity — YouTube/Slack scale — while Spanner/CockroachDB offer stronger distributed semantics natively.

**Data modelling still matters.** Primary key design decides range distribution: monotonic keys (timestamps, sequences) hotspot one range until splits catch up — use UUIDs, hash-sharded indexes (CockroachDB), or interleaved tables (Spanner) to co-locate parent/child rows. Secondary indexes are themselves distributed structures with write costs. Geo-partitioning (row-level placement by region column) keeps data near users and satisfies data-residency, with global tables replicated everywhere for reference data.

**What you give up.** Latency versus single-node (consensus on every write), operational complexity (cluster tuning, range management, upgrade discipline), some SQL features/performance corners (huge analytical joins belong in warehouses), and cost. Serializable aborts under contention require application retry logic.

## Worked example (hypothetical)

Hypothetical: a global SaaS billing platform, users in US/EU/APAC, strong consistency for invoices/payments, write volume beyond one Postgres primary, data-residency requiring EU customer data stay in EU. CockroachDB/Spanner design: tables geo-partitioned by region column, ranges homed in their region with replicas for survival; a payment transaction touches rows in one region, committing with local quorum in ~5–15 ms. Global reference tables (currencies, plans) replicated to all regions for local reads. Cross-region transactions (rare admin operations) pay 100+ ms and are kept off user paths. Primary keys use UUIDs to avoid range hotspots; invoices interleaved/co-located with accounts for single-range access. Contrast Vitess: viable if MySQL compatibility dominates, accepting weaker cross-shard transaction semantics. Contrast single Postgres + replicas: simpler and faster per write, but write ceiling and EU residency with global writes break it — the stated reasons for paying distributed-SQL costs.

## Comparisons & trade-offs

| System | Model | Consistency | Scaling unit | Notes |
|---|---|---|---|---|
| Spanner | Distributed SQL, TrueTime | External consistency | Splits, Paxos | Global, managed, premium cost |
| CockroachDB | Distributed SQL, HLC | Serializable | Ranges, Raft | Self-host/cloud, geo-partitioning |
| TiDB | MySQL-compatible distributed SQL | Snapshot/serializable-ish | Regions, Raft | HTAP with TiFlash columnar |
| Vitess | Sharded MySQL proxy | Per-shard ACID | MySQL shards | MySQL compat, weaker cross-shard |
| Postgres single node | Classic SQL | Serializable available | One primary | Simplest, write ceiling |

## Failure modes & traps

- **Monotonic primary keys** hotspotting one range; splits lag behind insert rate.
- **Cross-region transactions on hot paths** paying intercontinental RTT per commit.
- **Ignoring retry logic** for serialization aborts under contention.
- **Analytical queries on the transactional cluster** instead of exporting to a warehouse.
- **Assuming SQL compatibility is total:** feature gaps, planner differences, and index costs need testing.
- **Operational underestimation:** consensus clusters demand careful upgrades, clock health, and capacity headroom for rebalancing.

## Interview follow-ups

**Q: How does distributed SQL keep ACID across nodes?** A: Ranges replicated by consensus (Raft/Paxos), distributed transactions via 2PC with timestamps (TrueTime/HLC) for snapshot/serializable semantics.

**Q: What latency floor applies?** A: Consensus quorum RTT — milliseconds in-region, tens/hundreds cross-region; data placement near users is essential.

**Q: Spanner vs CockroachDB vs Vitess?** A: Spanner: TrueTime external consistency, managed global. CockroachDB: HLC serializable, geo-partitioning, self-hostable. Vitess: sharded MySQL, compatibility-first, weaker cross-shard transactions.

**Q: Primary key design rules?** A: Avoid monotonic hotspots (UUID/hash), co-locate related rows (interleaving), partition by region for locality/residency.

**Q: When is distributed SQL overkill?** A: When one primary plus replicas meets write volume and residency needs — consensus latency and ops complexity buy nothing then.

## Cheat sheet

- Sharded ranges + consensus replication + 2PC = SQL with horizontal writes.
- Latency floor is quorum RTT; place data near users, avoid cross-region hot txns.
- Key design prevents range hotspots; retries handle serializable aborts.
- Pay the complexity only when single-node SQL genuinely cannot serve.

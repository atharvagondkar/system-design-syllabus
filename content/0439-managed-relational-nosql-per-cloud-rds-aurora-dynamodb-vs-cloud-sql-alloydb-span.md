---
title: Managed relational/NoSQL per cloud: RDS/Aurora/DynamoDB vs Cloud SQL/AlloyDB/Spanner/Firestore/Bigtable vs Azure SQL/Cosmos DB
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 439
---
# Managed relational/NoSQL per cloud: RDS/Aurora/DynamoDB vs Cloud SQL/AlloyDB/Spanner/Firestore/Bigtable vs Azure SQL/Cosmos DB

> 18.3 Data, messaging & edge per cloud · Priority P0

## Definition

Managed databases per cloud span relational (RDS/Aurora, Cloud SQL/AlloyDB, Azure SQL), globally distributed SQL (Spanner, Aurora Global, Cosmos DB), and NoSQL (DynamoDB, Firestore/Bigtable, Cosmos DB). Choosing among them is choosing consistency, partitioning and operational models — the engine name matters less than the guarantees under failure and scale.

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           |      RDS/Aurora/DynamoDB vs Cloud      |
           | SQL/AlloyDB/Spanner/Firestore/Bigtable |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

Relational managed services automate patching, backups and failover for a single-writer database. Distributed databases trade SQL richness or strict consistency for horizontal scale and multi-region writes. The design skill is matching access patterns and consistency needs to the model, then pricing the operational burden you avoid.

## How it works

- **AWS**: RDS (Postgres/MySQL/etc., Multi-AZ synchronous standby), Aurora (storage-compute separation, 6-way replicated storage, fast failover, serverless v2 scaling, global database with async cross-region replicas, typically <1 s lag), DynamoDB (key-value/document, single-digit-ms, on-demand or provisioned capacity, global tables multi-region active-active with last-writer-wins, streams for CDC, TTL).
- **GCP**: Cloud SQL (managed Postgres/MySQL/SQL Server, HA regional), AlloyDB (Postgres-compatible, disaggregated storage, columnar engine for analytics, read pools), Spanner (globally distributed, externally consistent SQL, synchronous multi-region, scales horizontally; priced for premium use), Firestore (document, real-time sync, multi-region), Bigtable (wide-column, HBase API, massive throughput, single-region clusters with replication).
- **Azure**: Azure SQL Database (Hyperscale storage separation, geo-replication, serverless tier), Azure Database for PostgreSQL Flexible Server, Cosmos DB (multi-model APIs, five consistency levels from strong to eventual, RU/s provisioning or serverless, multi-region writes, global distribution as a setting).

Decision axes: access pattern (joins/transactions vs key lookups), scale ceiling (single-writer vertical vs partitioned horizontal), consistency (strict serialisable vs tunable/eventual), latency geography (single region vs multi-region active), and cost shape (instance hours vs per-request/RU).

```
aurora_storage: 6 copies across 3 AZs, quorum writes 4/6, reads 3/6 → survives AZ loss + 1 copy
dynamo_capacity: on-demand absorbs spikes; provisioned needs forecasting; hot partition = throttling regardless of table capacity
cosmos_RU: 1 RU ≈ 1 KB point read; complex queries cost tens–hundreds of RU — query shape is billing shape
```

Connection management is the hidden scaling limit: serverless/function fleets need proxies (RDS Proxy, AlloyDB/Cloud SQL connectors with pooling, Cosmos gateway/direct modes) or connection counts will cap you before CPU does.

Operational maturity differs more than feature lists: automated minor upgrades, performance insights (query-level wait analysis), and parameter tuning are managed to different degrees, and the escape hatches — read replicas, logical replication out, export to lake formats — decide lock-in. Backup strategy needs explicit RPO/RTO per database: continuous point-in-time recovery windows, cross-region snapshot copies for ransomware resilience, and restore drills timed end-to-end, because an untested backup is a hope. Encryption with customer-managed keys, private networking only, and audit logging to the security account are baseline settings in the landing zone, applied by policy rather than per-team memory.

## Worked example

Hypothetical payments ledger: strict consistency, multi-entity transactions, 8k TPS peak, EU residency, RPO 0 within region. Candidates: Aurora Postgres Multi-AZ (single writer, synchronous storage, familiar SQL), AlloyDB (similar, GCP), Azure SQL Hyperscale, Spanner if multi-region active writes become required. DynamoDB/Cosmos rejected: ledger invariants need multi-row transactions and ad-hoc audit queries. Sizing: writer instance sized for peak TPS with 40% headroom, read replicas for reporting, point-in-time recovery tested monthly, failover game-day measuring actual RTO (target <60 s). If the requirement changes to active-active across EU+US with strict consistency, Spanner is the shortlist of one — and its cost/minimum footprint enters the business case explicitly.

## Comparisons & trade-offs

| Dimension | AWS | GCP | Azure |
|---|---|---|---|
| Flagship relational | Aurora | AlloyDB / Cloud SQL | Azure SQL Hyperscale |
| Global strict SQL | — (Aurora Global is async) | Spanner | Cosmos strong (single-region writes for strict) |
| Key-value/document | DynamoDB | Firestore, Bigtable | Cosmos DB |
| Capacity model | Instance / on-demand requests | Instance / nodes | DTU-vCore / RU/s |
| CDC | DynamoDB Streams, DMS | Datastream | Change feed, Data Factory |

## Failure modes & traps

Hot partitions in DynamoDB/Cosmos/Bigtable from low-cardinality keys; treating async cross-region replicas as RPO-0; connection storms from serverless fleets; backups never restore-tested; RU/RCU under-provisioning causing throttling that looks like application bugs; choosing NoSQL then rebuilding joins/transactions in application code; minor-version upgrade windows ignored until forced.

## Interview follow-ups

**Q: Aurora vs RDS Postgres?** A: Aurora for storage scaling, fast failover, read replicas and serverless; RDS for engine choice, cost at small scale, or features Aurora lags.

**Q: When Spanner despite cost?** A: Global strict consistency with horizontal scale — financial ledgers, global inventory — where async replication conflicts are unacceptable.

**Q: DynamoDB single-table design?** A: Model access patterns first, overload keys/GSIs; accept denormalisation and application-side joins in exchange for predictable latency at scale.

**Q: Cosmos consistency choice?** A: Session consistency default for most apps; strong only where required (latency/cost), eventual for telemetry-like data.

**Q: Migration between clouds?** A: Logical replication/CDC (DMS, Datastream, Data Factory), dual-write avoidance, cutover rehearsal; proprietary features (global tables, RU semantics) are the lock-in to price.

## Deep dive — derivations, edge cases and decision rules

### Connections, quorums, and partition ceilings

Three different ceilings hide inside managed-database sizing. First, connections: by Little's law, required concurrency $L = \lambda W$, so a service doing $\lambda = 4{,}000$ queries per second at $W = 25$ ms needs only $100$ concurrent connections; fleets that open $2{,}000$ mostly idle connections exhaust database memory and file descriptors while doing no extra work, which is why RDS Proxy, Cloud SQL connectors, and Cosmos gateway mode exist. Second, quorum writes: Aurora-style $4/6$ write quorums tolerate losing two copies, but commit latency is set by the fourth-fastest acknowledgement, so tail latency of storage nodes becomes transaction latency. Third, partition throughput: DynamoDB, Cosmos DB, and Bigtable cap a single partition key well below table capacity, giving

$$\text{effective TPS} \le \min\left(\text{table capacity},\; \frac{\text{per-partition cap}}{\text{hottest key share}}\right)$$

A key receiving $20\%$ of writes therefore caps the table at five times the per-partition limit no matter how much total capacity is purchased.

### Second example: flash-sale inventory reservations

Take a hypothetical retailer reserving stock for $300$ SKUs during a sale: $25{,}000$ reservation writes per second, each item $1.5$ KB, with the top SKU taking $18\%$ of traffic ($4{,}500$ writes/second to one key). On a partition-capped store with a hypothetical per-partition ceiling of $1{,}000$ write units per second, that single SKU throttles while the table shows abundant spare capacity; write-sharding the hot SKU across $8$ suffixed keys cuts per-key load to about $560$ per second but makes available-stock reads an $8$-way scatter-gather and complicates the no-oversell invariant. Sensitivity: if item size grows to $4$ KB because marketing attributes are denormalised into the reservation item, write-unit consumption per reservation roughly triples, and the same traffic needs $8$ shards to become $24$, or the attributes move to a separate item. A relational alternative (Aurora/AlloyDB/Azure SQL) serialises the hot row instead: $4{,}500$ updates per second against one row with $0.4$ ms lock hold time needs $1.8$ seconds of lock time per second, which is impossible, so the invariant must move to queued allocation or pre-partitioned stock buckets either way.

### Where managed promises end

Asynchronous global replicas (Aurora Global, Cosmos multi-region with non-strong consistency, DynamoDB global tables) resolve concurrent writes by last-writer-wins or conflict procedures, silently discarding one side of a genuine business conflict. Serverless tiers scale compute faster than connection limits or IOPS ceilings, so the first saturation signal is often throttling, not CPU. Point-in-time recovery restores to a new cluster; applications with hard-coded endpoints or DNS caching can keep writing to the old primary during an incident. Minor-version auto-upgrades can change query plans overnight, which is a performance regression with no deploy to roll back.

### Decision rules

- If hottest-key share exceeds $5\%$ of writes, then design write-sharding or bucketed counters before choosing DynamoDB/Cosmos/Bigtable capacity.
- If $\lambda W$ is under $20\%$ of open connections, then insert a proxy or pooler before upsizing the database instance.
- If cross-region writes must never lose a committed transaction, then shortlist Spanner-class synchronous replication and price its minimum footprint explicitly.
- If a single row must absorb more than about $1/(2 \times \text{lock hold time})$ updates per second, then re-model the invariant; no engine fixes serialisation maths.

Backup economics also differ by model in ways sizing spreadsheets miss. Continuous point-in-time recovery for relational engines stores transaction logs proportional to write volume, so a write-heavy Aurora or AlloyDB cluster can spend more on backup retention than on storage itself. DynamoDB and Cosmos point-in-time features similarly scale with table size and churn. Test restores into an isolated account quarterly and time them: restoring $4$ TB at an effective $500$ MB/s takes over two hours before application validation, which may already breach the stated RTO and argues for warm standby replicas for the most critical datasets.

### Sources

- [Amazon Aurora overview](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/CHAP_AuroraOverview.html)
- [Google Cloud Spanner overview](https://cloud.google.com/spanner/docs/overview)

## Cheat sheet

- Aurora/AlloyDB/Azure SQL: storage-compute separation, single-writer SQL.
- Spanner: only global externally consistent SQL; premium pricing.
- DynamoDB on-demand vs Cosmos RU/s vs Firestore/Bigtable hot-row rules.
- Async global replicas ≠ RPO 0; state consistency per data class.
- Proxies/pooling before serverless fleets hit connection ceilings.

## Primary sources


- AWS Documentation, Choosing an AWS compute service (EC2, Lambda, ECS/EKS, Fargate, Batch): https://docs.aws.amazon.com/decision-guides/latest/decision-guides/choosing-aws-compute-service.html?tag=sekin0c-20
- Google Cloud Documentation, Gemini Enterprise Agent Platform name changes (Vertex AI -> Agent Platform, Agent Engine -> Agent Runtime, Vertex AI Search -> Agent Search, Vector Search 2.0 -> Agent Retrieval): https://cloud.google.com/gemini-enterprise-agent-platform/vertex-ai-name-changes
- Microsoft Learn, What is Foundry IQ? (Azure AI Search is now Foundry IQ; agentic retrieval): https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/what-is-foundry-iq

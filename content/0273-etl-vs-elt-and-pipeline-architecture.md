---
title: ETL vs ELT and pipeline architecture
group: 14 · Data engineering for systems
order: 273
---
# ETL vs ELT and pipeline architecture

> 14.1 Pipelines & quality · Priority P1

## Definition

ETL (Extract, Transform, Load) transforms data in a processing layer before loading it into the analytical store; ELT (Extract, Load, Transform) loads raw data first and transforms it inside the warehouse/lakehouse using its own compute. Modern practice is usually a lakehouse hybrid: land immutable raw data in object storage (bronze), clean and conform it (silver), and publish business-ready aggregates (gold) — the medallion architecture. The choice is about where transformation compute lives, how much raw history you retain, and how easily you can reprocess when logic or schemas change.

## Intuition

ETL made sense when warehouse storage and compute were scarce and expensive: clean before you load, store only what you need. Cheap object storage and elastic warehouse compute flipped the economics — raw data is now an asset, because every future question, bug fix, and schema change is easier if you can replay from source. ELT's intuition: never throw away information you cannot recreate; transform late, transform repeatedly, keep receipts.

## Diagram

```
ETL: [Source] --> [Transform] --> [Warehouse]
ELT: [Source] --> [Raw lake] --> [Transform in warehouse]  (keep raw)
```

## How it works / Formal theory

A pipeline architecture has four concerns regardless of acronym. **Ingestion**: batch extracts, change-data-capture (CDC) streams, or event streaming into a landing zone with source metadata (extract time, source system, batch ID). **Storage layers**: bronze (raw, append-only, as-received), silver (deduplicated, typed, conformed entities), gold (aggregates, marts, feature tables). **Transformation**: SQL models (dbt-style, versioned, tested) or Spark/Flink jobs, scheduled by an orchestrator (Airflow/Dagster) with dependency graphs. **Serving**: BI, reverse ETL, ML features. Key design quantities:

```
storage cost: raw retention 1 TB/day x 365 x ~$0.023/GB-month (S3-class)
  ~= 365 TB -> ~$8.4k/month at steady state before compression/tiering
reprocessing cost = raw_volume / transform_throughput; bounded by partitioning
freshness SLA: end-to-end latency = ingest lag + transform duration + publish
```

Open table formats (Iceberg, Delta Lake, Hudi) provide ACID transactions, schema evolution, and time travel over object storage, which is what makes ELT safe: raw tables are queryable, versioned, and rollback-able. Transformation placement then becomes per-dataset: PII tokenisation and heavy filtering may still happen pre-load (a genuine ETL step) for compliance or volume reasons, while business logic lives in warehouse SQL where analysts can iterate.

## Worked example

Hypothetical: a retailer ingests 400 GB/day of orders, clickstream, and inventory snapshots. ETL design: Spark jobs clean and aggregate, loading 30 GB/day into the warehouse; when finance later asks for a new returns definition, historical detail was discarded — the answer is unrecoverable. ELT design: raw lands in Iceberg tables partitioned by date (~400 GB/day, compressed columnar ~120 GB), silver models conform orders, gold builds daily revenue marts. A logic bug found in March is fixed in the model and backfilled from bronze for 90 days: 90 × 120 GB ≈ 11 TB scanned, a few hours of warehouse compute, no source-system re-extract. Storage cost of a year of raw compressed data ≈ 44 TB ≈ $1k/month object storage — cheap insurance. The trade accepted: warehouse compute bills for every reprocessing run, and raw PII in bronze demands access controls and retention policy.

## Comparisons & trade-offs

| Dimension | ETL | ELT | Lakehouse hybrid |
| --- | --- | --- | --- |
| Transform compute | External (Spark) | Warehouse | Both, per layer |
| Raw retention | Often discarded | Full | Full (bronze) |
| Reprocessing | Re-extract from source | Replay in place | Replay from bronze |
| Iteration speed | Engineer-gated | Analyst SQL | SQL-first, Spark for heavy |
| Compliance/PII | Filter before landing | Raw PII in warehouse | Tokenise at bronze boundary |
| Cost shape | Compute + small storage | Storage + warehouse compute | Balanced |
| Latency | Batch-friendly | Batch or micro-batch | Streaming into bronze possible |

## Failure modes & traps

- **Bronze as a swamp**: landing raw data with no cataloguing, ownership, or retention turns cheap storage into unfindable liability, including PII you must delete on request.
- **Transform logic duplicated** across ETL jobs and BI queries, so two dashboards disagree; single versioned model layer is the fix.
- **No idempotency**: rerunning a load duplicates rows; use merge/upsert on keys or partition overwrite so reruns are safe.
- **Schema drift breaking loads**: source adds/renames columns; contract tests and schema-evolution handling (next topics) prevent silent corruption.
- **Warehouse compute surprise**: ELT moves cost into per-query billing; unpartitioned full scans by every analyst model add up fast.
- Treating ELT as "no engineering": modelling, testing, and lineage are still required, just relocated.

## Interview follow-ups

**Q: When is ETL still right?** A: PII must never land raw, source volume is huge but signal tiny (filter at edge), transform needs specialised compute (ML, geospatial), or warehouse is weak/expensive.
**Q: How do you handle a transformation bug discovered after 6 months?** A: Fix model, backfill affected partitions from bronze, validate row counts and checksums against expectations, communicate restated figures. Impossible if raw was discarded.
**Q: Batch vs streaming into this architecture?** A: Same layers; streaming lands micro-batches into bronze continuously, silver/gold refresh incrementally. Choose by freshness SLA, not fashion.
**Q: Who owns quality?** A: Producers own contracts at ingestion, platform owns pipeline reliability, model owners own tests on silver/gold — with lineage connecting them.
**Q: Cost control levers?** A: Partitioning and clustering to prune scans, incremental models instead of full rebuilds, storage tiering for old bronze, warehouse auto-suspend and query quotas.

## Deep dive — derivations, edge cases and decision rules

The ETL-versus-ELT choice can be priced. Let raw data arrive at $V$ bytes per day, compress to a fraction $\gamma$ in columnar form, and be retained for $D$ days at storage price $p_s$ per byte-month. Bronze storage then costs about $V\gamma D p_s$ at steady state, growing linearly in retention. Against that, transformation and reprocessing cost scales with scanned bytes: a backfill over $D$ days scans $V\gamma D$ bytes at warehouse price $p_q$ per byte scanned, so the same retention that is cheap to store can be expensive to replay if models scan indiscriminately. Partition pruning changes the effective $V$ per query to only the partitions touched, which is why layout, not acronym, determines the bill.

$$\text{bronze cost} \approx V\gamma D p_s, \qquad \text{backfill scan} \approx V\gamma D_{\text{affected}}, \qquad E[\text{value of raw}] = P(\text{reprocess}) \times \text{cost of re-extract}$$

The option value of raw data completes the derivation. Keeping bronze is buying an option whose payoff is avoiding re-extraction — or avoiding impossibility — when logic changes, bugs surface, or new questions arrive. If the probability of needing history within the retention window is $q$ and re-extraction costs $R$ (or is impossible because source systems purge), raw retention is justified while storage cost stays below $qR$. ETL that discards detail is implicitly betting $q$ is near zero; the historical record of finance restatements and metric redefinitions suggests that bet usually loses, which is the quantitative form of the ELT intuition.

**Second hypothetical example.** Suppose, hypothetically, a SaaS company emits 1.8 TB of billing and usage events daily, compressing to $\gamma=0.25$, or 450 GB per day in bronze. Retaining 400 days stores 180 TB; at an illustrative 23 dollars per TB-month, that is about 4,100 dollars monthly — noticeable but small beside warehouse compute. A pricing-logic bug affecting 60 days requires scanning $60 \times 450$ GB $=27$ TB, feasible in hours with partition pruning. Sensitivity check: doubling retention to 800 days doubles storage to roughly 8,200 dollars monthly and doubles worst-case full backfill scans, so retention beyond regulatory need should move to colder, cheaper tiers rather than being deleted outright. If compression were half as effective, $\gamma=0.5$, both storage and scan costs double again, which argues for investing in column ordering and encoding before arguing about ETL versus ELT.

Edge cases beyond the standard list include deletion obligations: raw bronze makes erasure requests a search across every layer, snapshot, and backup, so tombstone propagation must be designed before the first request arrives. Streaming ingestion into bronze creates small files that poison later scans unless compaction runs continuously. Schema-on-read can silently reinterpret old data when a column's meaning changes but its name does not, producing trends that are artefacts of semantics, not business. Warehouse cost attribution fails when one team's exploratory scans consume the credits budgeted for production models, so per-model cost tagging is part of pipeline architecture. Raw landing zones are also an injection surface: unescaped strings from source systems become SQL or formula payloads downstream if models concatenate carelessly. Timezone-naive partition dates split a single business day across two partitions for global sources, corrupting daily aggregates in ways reconciliation may not catch.

Decision rules: if source systems cannot replay history, then land raw data regardless of transformation placement, because discarded detail is unrecoverable at any price. If personal data must never persist raw, then tokenise or filter in a genuine pre-load ETL step and accept the reprocessing limits, because compliance outranks option value. If analysts iterate on logic weekly, then put transformation in warehouse SQL with versioned models, because iteration speed dominates compute differences. If scans dominate the bill, then fix partitioning, clustering, and incremental models before re-architecting, because layout usually explains the cost that acronyms get blamed for.

### Sources
- [Apache Iceberg documentation](https://iceberg.apache.org/docs/latest/)
- [dbt documentation: Introduction](https://docs.getdbt.com/docs/introduction)

## Cheat sheet

- ELT: land raw, transform in warehouse; ETL: transform first. Default modern: medallion bronze/silver/gold.
- Raw retention buys reprocessing; price it — object storage is cheap, re-extraction may be impossible.
- Iceberg/Delta give ACID, time travel, schema evolution over object storage.
- Version transformations as tested code (dbt-style); one model layer, no dashboard SQL drift.
- Idempotent loads (merge/partition overwrite) make reruns and backfills safe.
- Tokenise PII at the boundary; catalogue bronze or it becomes a swamp.

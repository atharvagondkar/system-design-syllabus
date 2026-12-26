---
title: Schema evolution in data pipelines
group: 14 · Data engineering for systems
order: 277
---
# Schema evolution in data pipelines

> 14.1 Pipelines & quality · Priority P1

## Definition

Schema evolution is the controlled change of data structures over time — adding fields, widening types, renaming, deprecating — across producers, streams, tables, and consumers that deploy independently. In pipelines it spans event schemas (Avro/Protobuf/JSON Schema in a registry), table formats (Iceberg/Delta column evolution), and API payloads. The core problem: data outlives code, so old records must remain readable by new code and, during rollouts, new records by old code.

## Intuition

A schema is a contract with the past and future simultaneously. Additive, optional changes are safe because old readers ignore what they do not know and new readers default what is missing. Anything that removes, renames, or reinterprets a field breaks someone — usually a consumer you forgot existed, three teams away, reading last year's partitions. Evolution discipline is how you change without a flag day.

## Diagram

```
[Producer v1/v2] --> [Schema registry: compatibility check] --> [Consumers]
   safe: add optional + default; breaking: rename, retype, reuse field id
```

## How it works / Formal theory

Compatibility modes formalise safety. **Backward compatible**: new schema can read old data (add optional field with default, widen int→long). **Forward compatible**: old schema can read new data (remove optional field, narrow carefully). **Full compatible**: both. Registries (Confluent Schema Registry, AWS Glue) enforce a chosen mode at publish time, rejecting breaking changes in CI rather than production. Format mechanics differ: Avro resolves by field name with defaults; Protobuf by field number — never reuse a retired number, reserve it; JSON without a registry is schemaless and therefore governance-free, the worst of both worlds at scale. Table formats track column IDs so renames are metadata operations, not data rewrites.

```
safe: add optional field + default; widen numeric type; add enum value
      (only if consumers handle unknown values)
breaking: remove required field; rename; change type/semantics;
          reuse field id/number; make optional -> required
migration pattern: dual-publish v1+v2 -> migrate consumers -> drop v1
expand-contract: add new -> backfill/dual-write -> switch reads -> remove old
```

Semantic changes are the silent killers: same field, same type, new meaning (`amount` switches currency, `status=2` remapped). No registry catches those; versioned field names (`amount_usd_cents`) and contract review do. Long-lived storage adds a second axis: historical partitions keep old schemas, so readers must handle every version ever written, or you run migration jobs that rewrite history — priced by volume.

## Worked example

Hypothetical: a `user_events` stream, 40 consumers, needs `device_type` split into `device_os` and `device_form_factor`. Expand-contract plan: (1) add both new optional fields, producer populates old and new (dual-publish), registry check passes as backward compatible; (2) consumers migrate over 3 weeks, tracked via registry consumer inventory and query logs; (3) backfill silver table deriving new fields from old for 12 months of history — hypothetical 8 TB scan; (4) producer stops writing `device_type`, field marked deprecated, removed from schema a quarter later after confirming zero readers. Total elapsed time is weeks, zero downtime, zero broken dashboards. The naive rename-in-place alternative breaks every consumer at deploy time and corrupts historical reads.

## Comparisons & trade-offs

| Change | Compatibility | Handling |
| --- | --- | --- |
| Add optional field | Backward + forward | Default value; safest change |
| Add required field | Breaking | Make optional first, tighten later |
| Remove field | Forward only | Deprecate, confirm no readers, then drop |
| Rename field | Breaking (delete+add) | Dual-publish old+new, migrate |
| Widen type int→long | Backward | Check consumer numeric handling |
| Change semantics | Invisible to registry | New field name, contract review |
| Add enum value | Risky | Consumers must tolerate unknowns |

## Failure modes & traps

- **Enum addition breaking strict consumers** that throw on unknown values — a classic "compatible" change that pages you.
- **Field-number reuse in Protobuf** resurrecting old data with new meaning.
- **Default-value traps**: new field defaults to 0/false, indistinguishable from real zeros in analytics.
- **Zombie consumers**: an unowned job reading the old field blocks removal forever; inventory consumers via lineage/query logs before promising timelines.
- **Historical partitions forgotten**: new code reads only new schema and crashes or nulls on last year's data during backfills.
- **Registry bypass**: producers writing directly to topics/tables without registration, defeating enforcement.
- Big-bang version cutovers requiring simultaneous deploy across teams — they never are simultaneous.

## Interview follow-ups

**Q: Backward vs forward compatibility — which do you enforce?** A: Backward for streams feeding storage (new consumers read old data); full compatibility when independent deploy order is uncontrolled. State the rollout order the mode protects.
**Q: How do you rename a column in a lakehouse table?** A: Column-ID-based formats make it metadata-only; still dual-publish at the model layer because downstream SQL references names, and update consumers before dropping the old alias.
**Q: Producer wants a breaking change urgently. Process?** A: New topic/table version or dual-publish, consumer migration window with deadline, contract exception signed by owners — urgency does not repeal other teams' deploy schedules.
**Q: JSON vs Avro/Protobuf for events?** A: JSON is debuggable and bloated; binary formats give registry enforcement, compactness, and evolution rules. At scale, governance wins; keep JSON for low-volume, human-facing feeds.
**Q: How long keep old schema versions readable?** A: As long as data written under them is retained and queried — tie schema retention to data retention policy.

## Cheat sheet

- Additive + optional + default = safe; remove/rename/reinterpret = breaking.
- Registry enforces compatibility in CI; pick backward/forward/full by rollout order.
- Protobuf: never reuse field numbers. Avro: defaults resolve missing fields.
- Expand-contract: add, dual-write, migrate, remove — no flag days.
- Semantic changes need new field names; registries cannot see meaning.
- Inventory consumers before deprecating; history must stay readable.

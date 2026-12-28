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

## Deep dive — derivations, edge cases and decision rules

Compatibility is best treated as a relation between a writer schema $W$ and a reader schema $R$, not as a property of either alone. A change is safe for a particular rollout only if every writer-reader pair that can coexist resolves without losing information the reader depends on. If consumers deploy independently and each has a small probability $p$ of mishandling a nominally compatible change — an unknown enum, a widened integer overflowing a 32-bit column, a default that collides with a real value — then with $n$ consumers the chance at least one breaks is not $p$ but the complement of all surviving. Migration cost has the same multiplicative shape: dual-publishing pays extra bytes on every record for the whole overlap window, while backfill pays a scan of retained history, so the overlap duration, not the schema edit itself, is usually the expensive decision.

$$
P(\text{at least one consumer breaks}) = 1 - (1-p)^n, \qquad C_{\text{migrate}} \approx \lambda \, \Delta b \, T_{\text{overlap}} + \frac{V_{\text{history}}}{r_{\text{scan}}}
$$

Here $\lambda$ is records per second, $\Delta b$ the added bytes per record during dual-publish, $T_{\text{overlap}}$ the migration window, and $V_{\text{history}}/r_{\text{scan}}$ the backfill time at scan rate $r_{\text{scan}}$. This is why transitive compatibility matters: checking version 9 only against version 8 permits a chain of individually legal steps that version 9 can no longer read from version 1 partitions still inside retention. Registries that check against all previous versions, or a defined range, close that hole at the price of rejecting some locally harmless changes.

**Second example (hypothetical).** A payments event stream carries 25 million records per day and must split a free-text `channel` field into `channel_code` plus `channel_detail`, adding a hypothetical 18 bytes per record while both forms are published. Over a 45-day overlap the extra raw volume is $25 \times 10^6 \times 18 \times 45 \approx 20.3$ GB before compression — trivial. The real exposure is consumer count: with 60 downstream consumers and even a 2% per-consumer chance of mishandling the new enum-like codes, $1 - 0.98^{60} \approx 70\%$ that at least one breaks or silently misclassifies. Sensitivity check: halving the overlap to about 22 days halves the trivial storage cost but roughly doubles the chance some slow consumer is still unmigrated at cutover; doubling consumers to 120 pushes breakage probability to about 91% at the same per-consumer risk, which argues for spending effort on consumer contract tests and unknown-value handling rather than on shortening the window. Conversely, if per-consumer risk is driven to 0.2% by generated clients with tolerant readers, 60 consumers give only about 11% aggregate risk, and a shorter overlap becomes defensible.

Edge cases beyond the usual list: union-type branch reordering in Avro, where resolution follows branch matching and a reordered union can change which branch a default lands in; decimal logical types where widening precision but changing scale silently rescales money; nested records whose inner field gains a default while outer records written earlier lack the whole sub-record, so readers must default at two levels; distinguishing missing from explicit null in JSON, which many pipelines collapse and then cannot reconstruct; schema caches in long-lived consumers that keep resolving against a stale schema ID after the registry has moved on; and aliases that make a rename look safe in the table format while raw file readers bypassing the catalogue still see the old column name. Timestamps deserve special suspicion: changing a field from epoch milliseconds to epoch microseconds under the same name and type is a semantic break no registry can see.

Decision rules follow from the maths. If data retention exceeds consumer deploy cadence, then enforce transitive compatibility, because old partitions will meet new readers. If $n$ is large or consumers are externally owned, then choose full compatibility plus dual-publish, because aggregate breakage probability, not per-consumer risk, dominates. If a change alters meaning, units, or code mappings, then introduce a new field name even when types match, because registries validate structure, not semantics. If the field is an enum consumed by strict parsers, then ship tolerant-reader handling before the first new value is produced, because producer-first ordering converts a compatible change into an outage. If history volume makes backfill the dominant cost, then derive new fields at read time from retained old fields instead of rewriting, because a view is cheaper than a rewrite until query volume proves otherwise.

### Sources

- [Apache Avro specification — schema resolution](https://avro.apache.org/docs/current/specification/)
- [Confluent Schema Registry — schema evolution and compatibility](https://docs.confluent.io/platform/current/schema-registry/fundamentals/schema-evolution.html)

## Cheat sheet

- Additive + optional + default = safe; remove/rename/reinterpret = breaking.
- Registry enforces compatibility in CI; pick backward/forward/full by rollout order.
- Protobuf: never reuse field numbers. Avro: defaults resolve missing fields.
- Expand-contract: add, dual-write, migrate, remove — no flag days.
- Semantic changes need new field names; registries cannot see meaning.
- Inventory consumers before deprecating; history must stay readable.

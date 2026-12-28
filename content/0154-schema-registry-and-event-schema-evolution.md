---
title: Schema registry and event schema evolution
group: 7 · Async & streaming
order: 154
---
# Schema registry and event schema evolution

## Definition
A schema registry is a versioned store of event schemas (Avro, Protobuf, or JSON Schema) that producers and consumers consult so a payload can be validated and decoded without embedding the full schema in every message. Each registered version gets an ID; the producer writes that ID (Confluent's wire format uses a magic byte plus a 4-byte schema ID) ahead of the serialized bytes. Compatibility rules in the registry reject schema changes that would break existing readers or writers.

## Intuition
Events outlive the code that produced them: a message written today may be replayed by a consumer deployed next year, and old consumers keep running while new producers deploy. A registry is the contract desk between teams that deploy independently. Without it, a renamed field silently becomes nulls downstream; with it, the incompatible change fails at registration time, in CI, instead of at 3 a.m. in a consumer.

## Diagram

```text
Producer --register schema--> Schema registry (compatibility check)
Producer --message + schema id--> Topic --> Consumer --fetch schema-->
  decode with writer/reader resolution (Avro defaults, Protobuf numbers)
Breaking change rejected at registration, not discovered by consumers.
```

## How it works / Formal theory
Compatibility modes define which direction of change is safe. BACKWARD: new schema can read old data (add a field with a default; delete a field). FORWARD: old schema can read new data (delete a field with a default in the old schema; add a field old readers ignore). FULL: both. Transitive variants check against all previous versions, not just the latest — important when consumers lag several versions behind.

```
BACKWARD safe:  add field WITH default, remove any field
FORWARD safe:   remove field that HAD default, add any field
Unsafe always:  rename field, change type incompatibly (string -> int),
                add required field without default (breaks BACKWARD)
```

Avro resolution matches fields by name, fills missing fields from reader defaults, and promotes numeric types (int→long→float→double). Protobuf matches by field number, so numbers must never be reused and removed fields should be `reserved`. JSON Schema is weakest here: no binary compactness and compatibility checking is comparatively shallow. Subjects in Confluent Schema Registry are usually named `<topic>-key` and `<topic>-value`; subject naming strategies (topic, record, topic-record) decide whether one topic can carry multiple event types. The registry itself is a small replicated service (backed by a Kafka topic `_schemas` in Confluent's design) and clients cache schemas, so a brief registry outage does not stop already-running producers, but new schema registrations and cold-start consumers fail.

## Worked example
Hypothetical: `order-placed` v1 has fields `order_id` (string), `total_cents` (int), `currency` (string). A team wants `discount_cents` and to rename `total_cents` to `gross_cents`. Under BACKWARD_TRANSITIVE, adding `discount_cents` with default 0 passes; the rename fails because old data has no `gross_cents` and no default is declared. The safe path is two steps: v2 adds `gross_cents` with default 0 and keeps `total_cents`, producers dual-write; after consumers migrate, v3 drops `total_cents`. Payload overhead is 5 bytes of header per message; at a hypothetical 50,000 messages/sec that is 250 KB/sec — trivial against embedding a 600-byte JSON schema per message, which would cost 30 MB/sec.

## Comparisons & trade-offs

| Format | Wire size | Evolution strength | Notes |
|---|---|---|---|
| Avro | Compact binary | Strong, name-based, defaults | Needs registry for reader schema |
| Protobuf | Compact binary | Strong, number-based | Schema often in code, registry optional |
| JSON Schema | Large, text | Weak-moderate | Human-readable, easy debugging |
| Plain JSON, no registry | Large | None enforced | Breakage discovered by consumers |

## Failure modes & traps
- Renaming or retyping a field in place; both are breaking in Avro unless aliases/defaults are used carefully.
- Adding a required field without a default, then wondering why replaying last month's topic crashes new consumers.
- Checking compatibility only against the latest version while a slow consumer is five versions behind — use transitive modes.
- Reusing a Protobuf field number for a different meaning; old payloads decode into nonsense silently.
- Treating the registry as optional at runtime: producers that skip registration (`auto.register.schemas=false` misconfigured) emit unregistered IDs consumers cannot resolve.
- One giant shared schema for unrelated event types, coupling every team's releases.

## Interview follow-ups
**Q1: BACKWARD vs FORWARD — which do you pick for a topic with long retention?** BACKWARD (ideally transitive): new consumers must read old retained data during replay. FORWARD matters when old consumers must read new producers' data during a slow rollout; FULL covers both at the cost of slower change.
**Q2: How do you rename a field safely?** Add the new field with a default, dual-write, migrate readers, then drop the old field in a later version.
**Q3: What happens if the registry is down?** Cached schemas keep running producers/consumers working; new versions cannot register and cold consumers cannot fetch schemas, so treat it as a tier-1 dependency with replication.
**Q4: Why not just use JSON and be careful?** Care does not scale across teams and years of retention; the registry turns a social convention into a deploy-time check and shrinks payloads.

## Deep dive — derivations, edge cases and decision rules

Schema compatibility is a relation between two versions, and the registry's job is to check that relation before data flows. Formally, a reader schema $R$ can read data written with writer schema $W$ if every field $R$ requires is either present in $W$ with a promotable type or has a default in $R$. BACKWARD compatibility requires the new schema as reader to read all old data; FORWARD requires old readers to read new data; FULL requires both; transitive variants quantify over *every* previous version rather than only the immediately preceding one. The transitive check is where cost and safety trade off: checking version $n+1$ against all $n$ predecessors is $O(n)$ compatibility tests per registration, trivial computationally, but it constrains evolution because a field removed in version 5 and re-added with a different type in version 9 must still be readable against version 4 data sitting in a long-retention topic.

$$
\text{readable}(R, W) \iff \forall f \in R:\; f \in W \text{ with } \text{type}_W(f) \preceq \text{type}_R(f), \text{ or } f \text{ has a default in } R
$$

The wire-format economics also derive cleanly. Embedding a schema (or field names, as JSON does) costs bytes per message; referencing it by ID costs a fixed 5-byte header in Confluent's format. The break-even is immediate, but the subtler term is registry load: producers and consumers cache schemas by ID, so steady-state registry traffic is proportional to schema *churn* and instance restarts, not message rate — a cold-starting fleet of $N$ consumers each fetching $M$ schemas generates $N \times M$ requests in a burst, which is why registries need rate headroom for deploys rather than for throughput. Retention interacts with compatibility choice: the longer data lives, the older the writer schemas a new reader must handle, so required compatibility horizon equals topic retention plus consumer deployment lag.

**Second worked example (hypothetical).** A hypothetical insurance-claims topic retains events for 2 years for audit replay, at 3,000 events/sec averaging 900 bytes in Avro. JSON with field names would average roughly 1,350 bytes, so the registry-backed binary format saves about $450 \times 3{,}000 = 1.35$ MB/sec, roughly 116 GB/day before replication — meaningful but secondary. The binding constraint is evolution: claims consumers deploy quarterly, so at any moment readers span up to 4 schema versions, and a replay after a bug fix may run today's reader against 2-year-old writer schemas. That forces BACKWARD_TRANSITIVE as the only safe mode; non-transitive BACKWARD would permit a sequence of individually compatible steps whose composition breaks (add field with default in v5, remove the default in v6 because "everyone writes it now", then v7 reader crashes on v4 data lacking the field). Sensitivity: if retention were 7 days and all consumers deployed weekly, plain BACKWARD would suffice and evolution would be faster; the compatibility mode should be derived from retention × deploy cadence, not copied from a tutorial. A rename of `claimant_name` to `policyholder_name` under transitive rules needs the add-dual-write-drop dance stretched over at least one full consumer deploy cycle — realistically two quarters here — which is the true cost of the 2-year retention decision.

Edge cases are semantic, not syntactic. Compatibility checkers verify structure, not meaning: changing `amount` from dollars to cents, or `status` enum value 2 from `PENDING` to `REVIEW`, passes every check while corrupting every consumer. Enum evolution is asymmetric — adding a symbol breaks FORWARD readers that cannot handle unknown symbols in Avro unless a default symbol is declared. Default values themselves can be traps: a default of 0 for a new `discount_cents` silently conflates "no discount" with "written before discounts existed". Subject naming strategy mistakes (one subject for many event types, or record-name subjects colliding across teams) couple unrelated schemas. And a registry configured with `auto.register.schemas=true` in production lets any producer deploy an unreviewed schema straight into the contract, defeating the CI gate the registry exists to provide.

Decision rules: choose BACKWARD_TRANSITIVE whenever retention exceeds your slowest consumer's deploy cycle; choose FULL_TRANSITIVE when old and new consumers must coexist for long rollouts and you can afford slower change. Require defaults on every added field, forbid field-number reuse in Protobuf (enforce `reserved` in review), and treat semantic changes (units, enum meanings) as new fields or new event types, never edits. Disable auto-registration in production, register schemas in CI, and alert on registration failures as deploy blockers. Size the registry for cold-start bursts ($N$ instances × schemas) and run it replicated, since it gates deploys and cold starts even though steady-state traffic is cached.

### Sources

- [Confluent Schema Registry documentation](https://docs.confluent.io/platform/current/schema-registry/index.html)
- [Apache Avro documentation](https://avro.apache.org/docs/)

## Cheat sheet
- Header: magic byte + 4-byte schema ID (Confluent wire format).
- BACKWARD = new reader, old data; FORWARD = old reader, new data; FULL = both; transitive = check all versions.
- Safe: add field with default; remove field (BACKWARD). Unsafe: rename, incompatible retype, required field without default.
- Protobuf: never reuse field numbers; `reserved` removed ones.
- Clients cache; registry outage blocks registration and cold starts, not steady-state traffic.

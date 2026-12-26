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

## Cheat sheet
- Header: magic byte + 4-byte schema ID (Confluent wire format).
- BACKWARD = new reader, old data; FORWARD = old reader, new data; FULL = both; transitive = check all versions.
- Safe: add field with default; remove field (BACKWARD). Unsafe: rename, incompatible retype, required field without default.
- Protobuf: never reuse field numbers; `reserved` removed ones.
- Clients cache; registry outage blocks registration and cold starts, not steady-state traffic.

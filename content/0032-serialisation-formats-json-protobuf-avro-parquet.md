---
title: Serialisation formats: JSON, Protobuf, Avro, Parquet
group: 2 · Fundamentals
order: 32
---
# Serialisation formats: JSON, Protobuf, Avro, Parquet

> 2.2 Performance concepts · Priority P1

## Definition

Serialisation converts in-memory structures to bytes for network or storage. **JSON** is text, self-describing, universal. **Protobuf** is binary with an external schema and field numbers. **Avro** is binary with schema stored alongside/registered, strong schema-evolution support, common in streaming. **Parquet** is a columnar file format for analytics: data stored by column with encoding and compression per column chunk.

## Intuition

Format choice trades size, speed, schema discipline and query pattern. Row formats (JSON, Protobuf, Avro) suit record-at-a-time processing: APIs, events, RPC. Columnar formats suit scanning millions of rows for a few columns: analytics queries read only needed columns, and same-type values compress extremely well. Picking Parquet for an API or JSON for a petabyte scan are symmetric mistakes.

## Diagram

```text
Record:  JSON (text, schema-optional) | Protobuf/Avro (binary, schema)
         APIs, events, RPC: read whole record
Columnar: Parquet [col A][col B][col C]... scan 2 of 50 cols = 4% bytes
         analytics: read only needed columns, compress per column
```

## How it works / Formal theory

Size/speed characteristics (hypothetical record with 10 fields):

```text
JSON:     ~250 B (field names + text numbers), slow parse, human-readable
Protobuf: ~80 B (tags + varints), fast, schema required to decode
Avro:     ~75 B (no tags; schema defines order), fast, schema registry
Parquet:  columnar; dictionary + RLE + compression -> often 5-10x smaller
          than row JSON for analytical datasets
```

Schema evolution: Protobuf adds fields by number, reserves deleted numbers. Avro resolves writer vs reader schema (defaults for new fields, promotion rules) with a registry enforcing compatibility modes (backward/forward/full). JSON evolves by convention — flexible and dangerous; JSON Schema or contract tests add discipline. Parquet embeds schema in file metadata; adding columns is supported, renaming is painful.

Query pattern maths for columnar: a table with 50 columns, query aggregating 2 columns over 1B rows. Row format reads all 50 columns' bytes; Parquet reads 2/50 = 4% of data, further reduced by predicate pushdown (min/max statistics per row group skip chunks) and dictionary encoding. That is the difference between scanning 500 GB and 10 GB.

Streaming systems (Kafka-style) pair Avro/Protobuf with a schema registry: messages carry a schema ID, consumers fetch schema, compatibility checked at registration so producers cannot break consumers silently. Event design still matters: additive changes only, no semantic repurposing of fields.

## Worked example (hypothetical)

Hypothetical clickstream: 200k events/s, event = user_id, ts, page, device, campaign, ~200 B JSON.

```text
JSON ingest:     200k x 200 B = 40 MB/s = 3.5 TB/day
Avro (~70 B):    14 MB/s = 1.2 TB/day (plus compression gains)
Analytics: daily aggregation by campaign over 30 days
  row JSON scan: ~105 TB read
  Parquet (2 cols of 12, compressed): ~1-2 TB read
```

Architecture: producers emit Avro with registry-checked schemas to the log; stream processors consume row-wise; a compactor writes hourly Parquet partitions (by date/hour) to object storage for analytics. API responses to browsers remain JSON; internal RPC uses Protobuf. Each format sits where its trade wins.

```text
producers --Avro+registry--> event log -> stream jobs (row-wise)
                                      -> compactor -> Parquet on object store
analytics queries -------------------------------> scan few columns
browser API <--- JSON --- gateway <--- Protobuf --- services
```

## Comparisons & trade-offs

| Format | Size/speed | Schema | Best for |
|---|---|---|---|
| JSON | Largest, slowest | Optional/convention | Public APIs, debugging, config |
| Protobuf | Compact, fast | .proto, field numbers | Internal RPC, mobile payloads |
| Avro | Compact, fast | Registry, evolution rules | Event streaming, data pipelines |
| Parquet | Smallest for scans | Embedded in file | Analytics, data lake |

## Failure modes & traps

- **Schema-less event chaos**: producers change JSON fields freely; consumers break silently. Registry + compatibility checks.
- **Field-number reuse** (Protobuf) or incompatible Avro change deployed without registry gate.
- **Parquet tiny files**: millions of small files destroy scan performance; compact toward larger files (often ~100 MB–1 GB targets, workload-dependent).
- **JSON numbers/dates ambiguity**: no native date/binary; agree encodings (ISO-8601, base64) explicitly.
- **Over-nested documents** in columnar storage: shredding cost, poor compression.

## Interview follow-ups

**Q: Avro vs Protobuf for Kafka events?**
A: Both work with a registry; Avro's resolution rules suit evolving event schemas, Protobuf suits teams already on gRPC.

**Q: Why is Parquet fast for analytics?**
A: Column pruning, predicate pushdown via statistics, dictionary/RLE encoding, compression.

**Q: When keep JSON internally?**
A: Low volume, debuggability valued, heterogeneous consumers; cost is small there.

**Q: Schema change process?**
A: Additive only, defaults for new fields, compatibility check in CI/registry, deploy consumers first.

**Q: Binary format in logs/debugging?**
A: Tooling to decode with schema; log sampled decoded events, keep raw bytes for replay.

## Deeper mechanics

Format choice also interacts with evolution of the data itself. Event schemas accrete optional fields over years; consumers must tolerate unknown fields, and producers must never change a field's meaning — a price field silently switching from dollars to cents is a semantic breaking change no registry can detect. Documentation and ownership metadata in the registry, plus contract tests between producer and key consumers, guard the semantic layer. For analytics, partitioning layout matters as much as format: Parquet files partitioned by date and clustered by common filter columns enable partition pruning, while over-partitioning creates the tiny-files problem. Compression codec choice inside Parquet (snappy for speed, zstd for ratio) repeats the CPU-versus-bytes trade at file level. Finally, data contracts between teams — schema, freshness, quality checks, deprecation notice — turn format decisions into organisational agreements. In interviews, mentioning registries, compatibility modes and data contracts signals pipeline experience beyond naming formats.

## Cheat sheet

- Row formats for records/APIs/events; columnar Parquet for scans.
- Protobuf/Avro ~3x smaller and faster than JSON (hypothetical typical).
- Registry-enforced compatibility prevents producer/consumer breakage.
- Parquet wins via column pruning + pushdown + encoding; avoid tiny files.
- JSON at the edge for universality; binary inside for efficiency.

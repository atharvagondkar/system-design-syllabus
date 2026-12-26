---
title: Kafka retention, compaction and tiered storage
group: 7 · Async & streaming
order: 152
---
# Kafka retention, compaction and tiered storage

> 7.2 Kafka & stream processing · Priority P1

## Definition

Kafka **retention** deletes log segments by age (`retention.ms`) or size (`retention.bytes`), bounding how far back consumers can replay. **Log compaction** instead retains at least the latest record per key indefinitely, deleting superseded values — turning a topic into a changelog of current state per key, with tombstones (null values) marking deletions. **Tiered storage** offloads older segments to object storage (S3/GCS/Azure Blob) while keeping them readable through Kafka, decoupling retention length from broker disk. Cleanup policy per topic: `delete`, `compact`, or both.

## Intuition

Retention answers "how much history do we keep?"; compaction answers "do we need history, or only latest state per key?". Event topics need time-bounded history for replay and recovery. State topics — user profiles, configuration, materialised view changelogs — need the latest value per key forever, without storing every intermediate update. Tiered storage changes the economics of long retention: months of history on cheap object storage instead of broker SSDs, at higher read latency for old data.

## Diagram

```text
Partition log segments [old][...][active]
  Retention: delete segments past time/size (replay window bounded)
  Compaction: keep latest record per key (changelog/table snapshot)
  Tiered storage: old segments -> object storage, local disk for hot tail
```

## How it works / Formal theory

Segments roll by size/time; retention deletes whole closed segments past policy — deletion granularity is segment-level, so actual retention overshoots by up to a segment. Compaction: background log cleaner copies segments retaining the latest record per key, preserving original offsets (gaps appear); dirty ratio triggers cleaning; tombstones retained for `delete.retention.ms` (default 24 h) so consumers see deletions before tombstones vanish. Compacted topics underpin Kafka Streams state stores and ksqlDB tables, and consumer offsets/`__consumer_offsets` itself uses compaction.

```
Retention sizing: ingest rate x retention x RF / compression ratio
  e.g. 100 MB/s, 7 days, RF=3, 4x compression -> ~45 TB cluster-wide
Compaction keeps: latest per key + tombstones for delete.retention.ms
  min.cleanable.dirty.ratio default 0.5; segment.ms bounds compaction latency
Tiered storage: local retention short (hours-days), remote retention long (weeks-months)
  reads of remote segments fetch from object storage: higher latency, same API
```

## Worked example (hypothetical)

Hypothetical: two topics on one cluster. Order events: 200 MB/sec compressed to 50 MB/sec, retention 7 days, RF=3 → 50 × 86,400 × 7 × 3 ≈ 91 TB. Extending replay to 90 days for compliance reprocessing would need ~1.2 PB on brokers; tiered storage keeps 2 days local (~26 TB) and 88 days in object storage at a fraction of SSD cost, with replay reads slower but acceptable for rare reprocessing. User-profile changelog: 500M users, updates 10,000/sec; time retention would either lose profiles of inactive users or retain years of updates. Compaction retains latest profile per user — 500M records ≈ 500 GB at 1 KB — indefinitely, and a new consumer bootstraps current state by reading the compacted topic from the beginning.

## Comparisons & trade-offs

| Policy | Keeps | Deletes | Fits | Watch out |
| --- | --- | --- | --- | --- |
| Time/size retention | Recent history | Old segments | Event streams, replay windows | Retention < outage/replay need |
| Compaction | Latest per key | Superseded values | Changelogs, state, config | Tombstone retention, cleaner load |
| Compact + delete | Latest per key within window | Old and superseded | State with bounded history | Deleted keys vanish after window |
| Tiered storage | Long history, remote segments | Local copies after offload | Compliance, long replay | Remote read latency, vendor support |

## Failure modes & traps

- Retention shorter than maximum consumer downtime, causing offset-out-of-range and forced resets (data skipped or replayed from start).
- Compaction expected to be immediate; cleaner lag and dirty-ratio thresholds delay it, so deleted/superseded data lingers.
- Tombstone retention too short: consumers offline longer miss deletions and retain ghost state.
- Segment size too large, making retention deletion coarse and disk usage overshoot.
- Null keys on compacted topics: keyless records cannot compact and accumulate.

## Interview follow-ups

**Q: Retention vs compaction in one line?** A: Retention bounds history by age/size; compaction keeps latest value per key indefinitely.

**Q: How do Kafka Streams use compaction?** A: Changelog topics for state stores are compacted, so stores rebuild current state by replaying latest-per-key records.

**Q: Tiered storage trade-off?** A: Cheap long retention on object storage versus higher latency reading remote segments and operational dependency on the tier.

**Q: Consumer falls behind retention — what happens?** A: Offset out of range; auto.offset.reset policy (earliest/latest) decides skip or full replay, both usually bad — alert on lag versus retention.

**Q: Tombstone purpose and retention?** A: Null-value record deletes a key in compacted topics; retained for delete.retention.ms so all consumers observe the deletion.

Storage economics should be reviewed per topic: ingest rate, compression ratio, retention, replication and tiering together decide cost, and a single verbose topic can dominate cluster spend. Producer-side compression choice (lz4 for speed, zstd for ratio) and record format (Avro/Protobuf versus JSON) often save more than retention cuts. Compaction cleaner threads and I/O also need capacity headroom; an overloaded cleaner falls behind, dirty ratios climb, and compacted topics grow like uncompacted ones. Monitoring should cover cleaner lag, segment counts, disk usage per broker and remote-storage fetch latency where tiering is enabled.

Retention changes are operationally sensitive: shortening retention deletes data immediately and irreversibly, so changes deserve review, gradual rollout and confirmation that no consumer still needs the history being removed.

## Cheat sheet

- Delete policy: age/size-bounded history. Compact: latest per key forever.
- Segment-level deletion; compaction preserves offsets, leaves gaps.
- Tiered storage: short local, long remote retention on object storage.
- Retention must exceed worst consumer outage plus replay needs.

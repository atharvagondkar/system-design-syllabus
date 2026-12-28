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

## Deep dive — derivations, edge cases and decision rules

Retention and compaction are two different deletion predicates over the same segment structure, and their costs derive differently. Time-based retention deletes a closed segment only when its newest record is older than `retention.ms`, so effective retention overshoots the configured value by up to one segment's time span: if segments roll every `segment.ms` $= S$ and retention is $R$, data actually lives between $R$ and $R + S$, and disk planning must use the upper bound. Storage for a delete-policy topic is ingest multiplied by retention, replication and the inverse of compression, summed over partitions — linear in every knob, which is why retention extensions are budget decisions, not config tweaks.

$$
\text{bytes} \approx \frac{r_{\text{in}} \cdot R \cdot \text{RF}}{c}, \qquad R_{\text{effective}} \in [R,\; R + S], \qquad \text{dirty ratio} = \frac{\text{bytes in dirty (uncompacted) segments}}{\text{total log bytes}}
$$

Compaction cost is governed by the dirty ratio and the cleaner's throughput. The log cleaner rewrites dirty segments, keeping only the latest record per key; a segment becomes eligible when the dirty ratio exceeds `min.cleanable.dirty.ratio` (default 0.5). If updates arrive at rate $u$ bytes/sec and the cleaner can rewrite $k$ bytes/sec, compaction keeps up only if $k$ exceeds the rate at which dirty bytes accumulate, which for a keyspace of size $K$ bytes with random updates is roughly $u$ itself — every update dirties its segment. The steady-state size of a compacted topic is approximately the live keyspace plus one dirty tail: $K + u \cdot T_{\text{clean}}$, where $T_{\text{clean}}$ is how long dirty data waits before cleaning. Tombstones add a third term: deleted keys occupy space for `delete.retention.ms`, so a topic with heavy churn carries tombstone bytes proportional to delete rate × that window.

**Second worked example (hypothetical).** Take a hypothetical device-registry changelog: 80 million devices, 400-byte records, so live state $K \approx 32$ GB before replication; updates arrive at 25,000/sec (10 MB/sec). With `segment.ms` of 1 hour and dirty-ratio threshold 0.5, suppose cleaning effectively processes the tail every 2 hours, so the dirty tail is about $10 \text{ MB/s} \times 7{,}200 \text{ s} = 72$ GB — more than double the live state. Tightening `segment.ms` to 15 minutes and the dirty ratio to 0.2 cuts the tail to roughly 18 GB but makes the cleaner rewrite segments far more often, raising broker I/O. Sensitivity on the delete-policy side: a hypothetical telemetry topic ingesting 30 MB/sec compressed, RF $=3$, retention 14 days needs $30 \times 86{,}400 \times 14 \times 3 \approx 109$ TB; extending retention to 60 days for an audit requirement multiplies that to about 466 TB locally, whereas tiered storage with 3 days local keeps roughly 23 TB on broker disk and pushes the remaining ~443 TB (pre-replication accounting aside) to object storage, where the dominant cost becomes retrieval requests during rare replays rather than provisioned SSD.

Edge cases are mostly about timing guarantees compaction does *not* give. Compaction is asynchronous and best-effort: a superseded value can survive for hours, so compaction is never a privacy-erasure mechanism, and a consumer reading a compacted topic from the beginning may still see intermediate values in the dirty tail — it must apply last-write-wins itself. Keys that are updated once and never again still pin their segment's other records until cleaning; conversely, a hot key updated every second generates a long dirty tail of near-identical records. With `cleanup.policy=compact,delete`, a key not updated within the retention window disappears entirely, which silently breaks bootstrap-from-beginning for state stores. Tiered storage adds failure modes of its own: remote segment fetch latency turns a consumer replay into an object-store workload, and deleting the remote tier's bucket or misconfiguring credentials makes old offsets unreadable while metadata still claims they exist.

Decision rules: set retention to at least maximum expected consumer downtime plus replay time plus a safety factor of 2, and alert when lag (in time) exceeds 50% of retention. Keep segment size small enough that retention overshoot $S$ is under ~10% of $R$. For compacted topics, size broker disk for live keyspace plus dirty tail at your measured update rate, not for live keyspace alone; set `delete.retention.ms` longer than the longest consumer outage (24 h default is a floor, not a target, if consumers can be down for a weekend). Choose tiered storage when required retention exceeds roughly 2–4 weeks at high ingest, and verify remote-fetch throughput with a test replay before relying on it for compliance.

### Sources

- [Apache Kafka documentation](https://kafka.apache.org/documentation/)
- [Kafka topic configuration reference](https://kafka.apache.org/documentation/#topicconfigs)

## Cheat sheet

- Delete policy: age/size-bounded history. Compact: latest per key forever.
- Segment-level deletion; compaction preserves offsets, leaves gaps.
- Tiered storage: short local, long remote retention on object storage.
- Retention must exceed worst consumer outage plus replay needs.

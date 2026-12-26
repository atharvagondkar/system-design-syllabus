---
title: Batch pipeline design: partitioning, idempotent reruns
group: 14 · Data engineering for systems
order: 274
---
# Batch pipeline design: partitioning, idempotent reruns

> 14.1 Pipelines & quality · Priority P1

## Definition

A batch pipeline processes a bounded chunk of data on a schedule — hourly, daily — transforming inputs into output tables or files. Sound batch design rests on two pillars: partitioning, which divides data into independently processable and replaceable slices (usually by date), and idempotency, which guarantees that rerunning the same partition produces the same output with no duplicates or side effects. Together they make backfills, retries, and late-data restatement routine instead of terrifying.

## Intuition

Treat each partition as a pure function: output(partition) = f(input(partition), code_version). If that holds, failure recovery is "run it again", backfill is "run it for old dates", and correctness checking is "compare partition checksums". Every batch horror story — duplicated revenue, half-written tables, un-rerunnable jobs — traces to violating that purity with appends, wall-clock dependencies, or shared mutable state.

## Diagram

```
[Source] --> [Partition by date] --> [Transform] --> [Atomic overwrite]
   rerun same partition = same output (idempotent, no appends)
```

## How it works / Formal theory

Partition by the natural query and arrival dimension, almost always event/ingest date, sometimes plus a coarse key (country, tenant tier). Partition size targets: files of roughly 128 MB–1 GB for columnar formats; too many small files destroy query performance through metadata and open-file overhead (the small-files problem), too few huge partitions make reruns expensive and parallelism poor. Write pattern for idempotency is **partition overwrite / atomic swap**: write to a staging location, validate, then atomically replace the target partition (table-format commit in Iceberg/Delta, or rename swap in object storage). Readers see old or new, never half.

```
partitions_touched(backfill) = days x partitions_per_day
rerun cost ~= partition_bytes / throughput_per_worker / parallelism
file count target: partition_bytes / 256 MB  (order of magnitude)
exactly-once output = deterministic transform + atomic partition commit
                     + dedupe/merge keys for row-level identity
```

Scheduling uses data-aware orchestration: a task runs when its input partitions are complete (sensors/watermarks), not merely when the clock says so. Late data policy decides how many trailing partitions each run restates — e.g., every daily run reprocesses the last 3 days to absorb late arrivals. Backfills run the same code path as normal runs with a date range parameter; a separate backfill code path is a bug farm. Resource isolation matters: backfills get capped concurrency so they cannot starve the production schedule or the warehouse.

## Worked example

Hypothetical: daily orders pipeline, 2 TB/day raw events compressing to 300 GB/day columnar, partitioned by date. At 256 MB target files, that is ~1,200 files/day — healthy. A transform bug corrupts 14 days of gold revenue. Fix and backfill: 14 partitions × 300 GB = 4.2 TB scanned; at a hypothetical aggregate throughput of 2 GB/s, ~35 minutes of compute, run with concurrency cap 4 partitions at once to protect the warehouse. Because writes are partition overwrites, the backfill can be rerun after a mid-run failure with zero cleanup. Contrast the append-only version: duplicates require manual dedupe queries and nobody trusts the result. Validation per partition: row count within expected band, sum(revenue) reconciled to source control total within 0.01%, null-rate checks — failing partitions do not publish.

## Comparisons & trade-offs

| Choice | Pros | Cons | Use when |
| --- | --- | --- | --- |
| Date partitioning | Pruning, easy backfill | Hot partition if skewed | Default for event data |
| Hash/key partitioning | Even parallelism | No date pruning | Joins, per-tenant processing |
| Partition overwrite | Idempotent, atomic | Rewrites whole slice | Default write pattern |
| Merge/upsert | Handles late updates | Costlier, key management | Mutable entities, CDC |
| Append-only | Fast writes | Duplicates on rerun | Immutable raw landing only |
| Full-table rebuild | Simple | Cost grows with history | Small dimension tables |

## Failure modes & traps

- **Small-files problem**: streaming micro-batches or over-partitioning (date × hour × country × ...) creates millions of tiny files; queries spend longer listing than reading. Compact regularly.
- **Non-deterministic transforms**: `now()`, random sampling without seed, or unordered `LIMIT` make reruns differ from originals and break reconciliation.
- **Partial publish**: writing directly into the live partition; a crash leaves half data visible. Stage, validate, atomic-swap.
- **Clock-based scheduling**: job runs at 02:00 whether upstream landed or not, publishing empty partitions that downstream treats as truth.
- **Backfill storms**: uncapped historical reruns saturate compute and delay today's SLA; cap and prioritise.
- **Skewed partitions**: one tenant/country is 60% of volume; that partition dominates runtime — sub-partition or salt the key.
- Silent schema change in inputs shifting column meanings mid-backfill; pin schema version per run.

## Interview follow-ups

**Q: How do you guarantee exactly-once output from at-least-once execution?** A: Deterministic transform plus atomic partition overwrite (or merge on stable keys); retries replace, never append, so duplicates cannot accumulate.
**Q: Late data arrives 5 days after the partition published. Policy?** A: Restatement window: rerun trailing N partitions each cycle, or trigger targeted rerun on late-arrival detection; beyond the window, book corrections as adjustments and say so.
**Q: Partition granularity trade-off?** A: Finer partitions prune better and rerun cheaper but multiply files and metadata; target 128 MB–1 GB files and partition only on columns queries actually filter.
**Q: How do you validate a backfill?** A: Row counts, control-total reconciliation, checksum/sample comparisons vs previous version, and downstream dashboard spot checks before declaring done.
**Q: Daily batch vs streaming for this dataset?** A: Freshness SLA decides; if stakeholders act on hourly data, micro-batch/stream; daily batch is cheaper and simpler to make correct.

## Cheat sheet

- Partition = pure function slice; rerun and backfill are the same operation.
- Write via staging + validation + atomic partition overwrite; never append to curated tables.
- Target 128 MB–1 GB files; compact small files; watch partition skew.
- Schedule on data completeness, not clock time; restate a trailing window for late data.
- Cap backfill concurrency; validate counts and control totals before publish.
- Deterministic code only: no wall-clock or unseeded randomness in transforms.

---
title: Batch vs stream processing (Lambda/Kappa)
group: 7 · Async & streaming
order: 160
---
# Batch vs stream processing (Lambda/Kappa)

## Definition
Batch processing computes over a bounded, complete dataset on a schedule (hourly/daily jobs over files or tables); stream processing computes continuously over unbounded events as they arrive. The Lambda architecture runs both: a batch layer recomputes correct results over all data, a speed layer approximates recent data with streaming, and a serving layer merges them. The Kappa architecture drops the batch layer: one streaming system processes live data and, for reprocessing, replays retained events through the same code.

## Intuition
Batch is doing the accounts at month-end with every receipt present: accurate, but late. Streaming is estimating the balance from each transaction as it happens: immediate, but exposed to late and out-of-order data. Lambda pays for two systems to get both accuracy and immediacy. Kappa bets that a good streaming engine plus long event retention makes the second system unnecessary — reprocessing is just streaming over old events faster than real time.

## Diagram

```text
Lambda: stream path (approx, fast) + batch path (exact, slow)
        serving layer merges; two codebases to keep in sync
Kappa:  one stream processor; reprocess by replaying retained log
        simpler, if log retention + processor can redo history
Batch: bounded data, exact. Stream: unbounded, latency-bounded.
```

## How it works / Formal theory
Lambda's cost is duplicated logic: the same aggregation written in a batch framework (Spark SQL) and a streaming framework (Flink/Kafka Streams), drifting apart in edge cases, plus merge logic in the serving layer. Kappa requires the event log to retain history long enough to rebuild state (Kafka retention or tiered storage, or events archived to object storage), deterministic stream processing so replay reproduces results, and enough throughput headroom to replay faster than live.

```
replay_time = retained_events / replay_throughput
Kappa viable if: replay_time acceptable AND logic is expressible as stream processing
Batch favoured if: full-table joins/scans, huge historical recompute, ML training sets
```

Modern lakehouse practice blurs the line: the same table format (Iceberg/Delta) accepts streaming writes and batch reads, and engines like Spark Structured Streaming or Flink run one codebase in both modes. The real decision is usually freshness requirement versus recompute cost. If results must be correct within minutes and history is months, streaming with late-data handling wins. If correctness is audited and freshness is daily, batch is simpler and cheaper per byte. Hybrid is common: streaming for operational views, batch for billing-grade reconciliation, with the batch output as the audited truth.

## Worked example
Hypothetical: clickstream of 20,000 events/sec, 1.7 billion/day. A dashboard needs minute-level counts; finance needs exact daily attribution. Lambda: Flink maintains approximate minute counts (late events beyond 10 minutes dropped), Spark recomputes the day overnight from Parquet in object storage, serving layer prefers batch numbers once available. Two codebases encode "valid click" filtering and disagree twice a quarter. Kappa alternative: retain 90 days of events (20,000 × 86,400 × 90 ≈ 156 billion events; at 300 bytes compressed ≈ 47 TB in tiered storage). Reprocessing a logic change replays 90 days; at 2 million events/sec replay throughput that takes ~22 hours — too slow for iteration, so the team keeps batch for historical recompute and streaming for freshness, but generates both from one SQL definition compiled to both engines to stop drift.

## Comparisons & trade-offs

| Aspect | Batch | Stream | Lambda | Kappa |
|---|---|---|---|---|
| Freshness | Minutes–days | Seconds | Seconds (approx) + exact later | Seconds |
| Correctness | Highest, complete data | Late-data caveats | Batch layer corrects | Depends on retention/replay |
| Codebases | One | One | Two + merge | One |
| Reprocessing | Rerun job | Replay log | Rerun batch | Replay through stream job |
| Cost profile | Bursty compute, cheap storage | Always-on compute | Both | Always-on + long retention |

## Failure modes & traps
- Lambda logic drift: batch and speed layers implement subtly different rules, and the merge hides it until numbers jump at midnight.
- Kappa with 7-day retention discovering a bug that corrupted 30 days of state; replay cannot reach far enough.
- Non-deterministic streaming code (wall clock, external lookups without versioning) so replay gives different answers than live processing did.
- Streaming everything when the business reads a daily report; always-on clusters burn money for freshness nobody uses.
- Batch jobs with no idempotency: a rerun double-writes partitions and downstream sums inflate.
- Ignoring late data in streaming and calling the output exact.

## Interview follow-ups
**Q1: When do you still choose Lambda-style dual paths?** When audited exactness and second-level freshness are both hard requirements and replaying history through the stream processor is too slow or logic needs full-table joins.
**Q2: What makes Kappa feasible?** Long, cheap event retention; deterministic processing; replay throughput well above live rate; state rebuild tooling.
**Q3: How do you prevent batch/stream logic drift?** Single definition (SQL or shared library) compiled/run on both engines, plus reconciliation checks comparing outputs over overlapping windows.
**Q4: Freshness requirement is 5 minutes, data is 50 TB history. Approach?** Stream for the recent window, batch/lakehouse for history, serving layer unions them — or incremental batch every few minutes if the engine supports it cheaply.

## Cheat sheet
- Batch: bounded, complete, late. Stream: unbounded, immediate, late-data handling required.
- Lambda = batch + speed + merge; cost is duplicated logic.
- Kappa = stream only + replay for reprocessing; needs retention and determinism.
- Replay time = retained events / replay throughput; check before committing.
- Lakehouse tables let one storage layer serve both modes.
- Match freshness spending to an actual consumer requirement.

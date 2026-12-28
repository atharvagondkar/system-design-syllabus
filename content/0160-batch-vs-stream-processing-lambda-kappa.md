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

## Deep dive — derivations, edge cases and decision rules

Batch and stream differ in which variable is bounded: batch bounds the dataset and lets latency float, streaming bounds latency and lets completeness float. The economics derive from utilisation. A batch job processing volume $V$ at throughput $\mu_b$ runs for $V/\mu_b$ and can use bursty, preemptible capacity that is idle the rest of the day; a streaming job must provision for peak rate $\lambda_{\text{peak}}$ continuously, so its cost scales with peak-to-average ratio. If traffic has peak:average of 5:1, an always-on streaming cluster sized for peak runs at 20% average utilisation, while batch pays only for bytes processed. Kappa's feasibility derives from replay arithmetic: reprocessing history $H$ events at replay throughput $\mu_r$ while also keeping up with live ingest $\lambda$ takes $H/(\mu_r - \lambda)$, and retention must cover the oldest event a rebuild might need — which is set by bug-discovery latency, not by product requirements.

$$
T_{\text{replay}} = \frac{H}{\mu_r - \lambda}, \qquad \text{stream utilisation} = \frac{\lambda_{\text{avg}}}{\lambda_{\text{peak}}}, \qquad \text{retention} \ge T_{\text{bug discovery}} + T_{\text{replay}}
$$

Lambda's hidden cost is a consistency term: two implementations of the same logic produce two answers, and the serving layer's merge rule decides which is shown, so discrepancies appear as step changes when batch results overwrite speed-layer estimates. The magnitude of the jump equals the speed layer's error — late events dropped, approximations used — which means Lambda does not eliminate streaming inaccuracy, it schedules its correction. Modern unified engines (one SQL definition run in batch and streaming modes over lakehouse tables) attack exactly this term by making the two paths the same code over the same storage, at the price of accepting the engine's streaming semantics.

**Second worked example (hypothetical).** A hypothetical retail inventory system receives 8,000 stock events/sec average, 30,000/sec peak during sales. Store staff need stock levels within 1 minute; finance needs exact end-of-day valuation. Streaming-only (Kappa): retain 180 days for rebuilds — $8{,}000 \times 86{,}400 \times 180 \approx 124$ billion events, at 250 bytes compressed about 31 TB in tiered/object storage, feasible. But replaying 180 days at a generous 1.5 million events/sec takes about 23 hours, so a logic fix discovered Monday reaches production Tuesday; if the business expects same-day correction, Kappa alone fails the operational requirement even though it is architecturally clean. Sensitivity: retaining 30 days instead cuts replay to under 4 hours and storage to ~5 TB, but a bug discovered after 6 weeks (a monthly finance close is often when errors surface) can no longer be repaired by replay. The hybrid that falls out of the numbers: stream for the 1-minute operational view, nightly batch over lakehouse tables for valuation and as the repair path for history, one shared SQL definition for "available stock" compiled to both, and reconciliation comparing stream vs batch per store per day with an alert threshold (e.g. divergence above 0.1% of units). Cost check: the streaming cluster sized for 30,000/sec peak at 27% average utilisation is the price of the 1-minute freshness; if staff actually tolerate 15 minutes, micro-batch every 5 minutes over the same tables removes the always-on cluster entirely.

Edge cases punish whichever assumption was left implicit. Kappa with non-deterministic processing — wall-clock windows, unversioned dimension lookups, random sampling — replays to a different answer than live processing produced, and the divergence is undetectable without reconciliation. Batch jobs that are not idempotent double-count on rerun, and late-arriving files silently change "final" partitions unless partitions are versioned or watermarked by completeness. Lambda merges can double-count the overlap window if batch and speed layers both include recent data without careful boundary alignment. Streaming jobs with state that grows unboundedly (exact distinct counts over all history) quietly convert a streaming system into a state-management problem batch would have solved by scanning. Schema changes mid-retention break replay of old events unless evolution rules were enforced from the start.

Decision rules: start from the freshness requirement a named consumer actually has — seconds justify streaming, minutes may be micro-batch, daily means batch — and price always-on capacity at peak:average utilisation before committing. Choose Kappa only if retention covers bug-discovery latency plus replay time and $T_{\text{replay}}$ fits your correction window; compute both numbers, do not assume them. If audited exactness and low latency are both hard requirements, run dual paths but generate them from one definition and reconcile continuously with numeric thresholds. Make batch reruns idempotent by partition overwrite, make streaming deterministic (event-time logic, versioned lookups), and archive raw events to object storage regardless of architecture — cheap immutable history is what keeps every future option open.

### Sources

- [Apache Kafka documentation](https://kafka.apache.org/documentation/)
- [Spark Structured Streaming programming guide](https://spark.apache.org/docs/latest/structured-streaming-programming-guide.html)

## Cheat sheet
- Batch: bounded, complete, late. Stream: unbounded, immediate, late-data handling required.
- Lambda = batch + speed + merge; cost is duplicated logic.
- Kappa = stream only + replay for reprocessing; needs retention and determinism.
- Replay time = retained events / replay throughput; check before committing.
- Lakehouse tables let one storage layer serve both modes.
- Match freshness spending to an actual consumer requirement.

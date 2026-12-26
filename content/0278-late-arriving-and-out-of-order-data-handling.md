---
title: Late-arriving and out-of-order data handling
group: 14 · Data engineering for systems
order: 278
---
# Late-arriving and out-of-order data handling

> 14.1 Pipelines & quality · Priority P1

## Definition

Late-arriving data reaches a pipeline after the window or partition it belongs to has already been processed; out-of-order data arrives in a sequence different from event time. Causes include mobile clients offline for days, retries, clock skew, batch sources, and network partitions. Handling them requires distinguishing event time (when it happened), ingestion time (when you received it), and processing time — and deciding, per dataset, how long to wait, what to restate, and what to drop.

## Intuition

Every aggregation over time faces a completeness-versus-freshness trade: publish now with 98% of data, or wait and be correct but stale. There is no free correctness — only an explicit policy. Mature systems state their lateness budget ("daily revenue is final after 72 hours; intraday figures are provisional") and design restatement mechanics to match, instead of pretending data arrives in order.

## Diagram

```
[Events: event_time vs arrival_time] --> [Watermark] --> [Window output]
        late data: allowed lateness -> upsert / restate partition
```

## How it works / Formal theory

Streaming systems use **watermarks**: a watermark W asserts that events with event time < W are (mostly) complete, allowing windows ending before W to emit results. Watermarks advance as `max_event_time_seen - allowed_lateness`, per partition, taking the minimum across inputs. **Allowed lateness** keeps window state alive for late events to update results; beyond it, events go to a side output / late-data topic for separate handling. Batch systems use the equivalent: **restatement windows** that reprocess trailing partitions. Idempotent merges make restatement safe:

```
watermark = min_over_partitions(max_event_time) - lateness_bound
window [t, t+1h) emits when watermark > t+1h; state kept until +allowed_lateness
merge: upsert on (entity_id, event_time) or partition overwrite from raw
late fraction curve: measure % arriving after 1h/6h/24h/72h to set policy
```

State cost grows with allowed lateness: keeping 7 days of window state for high-cardinality keys is memory-expensive, which pushes design toward tiered correction — streaming emits provisional results fast, batch restates authoritatively later (the Lambda/Kappa reconciliation pattern). Exactly-once upserts need stable keys; without them, restatement by full partition recompute from raw bronze is the reliable path.

## Worked example

Hypothetical: a fitness app syncs workouts when phones regain connectivity. Arrival analysis (hypothetical): 90% of events within 1 hour, 97% within 24 hours, 99.5% within 7 days, tail beyond that mostly abandoned devices. Product needs a live leaderboard (freshness) and weekly activity reports (correctness). Design: streaming job with 2-hour allowed lateness powers the leaderboard, labelled provisional; daily batch recomputes the trailing 7 partitions from raw, publishing final numbers; events later than 7 days land in a late table, counted and sampled but excluded from reports, with the exclusion documented. Storage/compute price: recomputing 7 partitions daily costs 7x a single partition — accepted, and bounded, because partition overwrite keeps it idempotent. The interview-grade move is presenting the arrival curve and deriving the windows from it.

## Comparisons & trade-offs

| Strategy | Freshness | Correctness | Cost | Fits |
| --- | --- | --- | --- | --- |
| Wait for completeness | Poor | High | Low | Regulatory/finance finals |
| Watermark + allowed lateness | Good | Good within bound | State memory | Streaming aggregates |
| Provisional + batch restate | Excellent | High eventually | Duplicate pipelines | Leaderboards + reports |
| Drop late data | Excellent | Biased results | Lowest | Telemetry, sampling-tolerant |
| Upsert/merge corrections | Good | High | Key management | Entity state, CDC |

## Failure modes & traps

- **Processing-time windows** masquerading as event-time truth: a backlog replay shifts metrics into the wrong day.
- **Watermark stalls**: one idle or dead partition holds the minimum watermark forever and windows never emit; idle-source detection required.
- **Unbounded state** from generous allowed lateness on high-cardinality keys — memory blowup in the streaming job.
- **Restatement without communication**: numbers change silently under stakeholders; version outputs and label provisional vs final.
- **Clock-skewed clients** emitting future timestamps that drag watermarks forward and flush windows early; clamp event times to sane bounds.
- **Double-counting on correction**: appending late events to aggregates instead of recomputing or upserting.
- Assuming lateness distribution is static; a client bug or outage shifts it overnight — monitor arrival lag percentiles.

## Interview follow-ups

**Q: How do you choose allowed lateness?** A: Measure arrival-lag distribution, weigh business cost of stale vs wrong, check state cost; revisit after incidents. Numbers first, policy second.
**Q: Event arrives after final publication. Options?** A: Restate with version bump, book as adjustment in next period, or drop with documented threshold — finance contexts usually require adjustment trails, analytics tolerates restatement.
**Q: Out-of-order within a session — sessionisation impact?** A: Buffer per key until watermark passes gap timeout; late events can merge two sessions, so session outputs must be retractable or provisional.
**Q: How do watermarks interact with backfills?** A: Replay historical data with event-time watermarks, not wall clock; bounded sources emit final watermark at end-of-input to flush all windows.
**Q: Exactly-once with late corrections?** A: Idempotent upserts on stable keys or partition recompute from raw; append-only aggregates cannot be corrected safely.

## Cheat sheet

- Separate event time, ingestion time, processing time — always store both timestamps.
- Watermark = completeness assertion; allowed lateness trades state for correctness.
- Measure the arrival-lag curve; derive restatement windows from it.
- Provisional streaming + authoritative batch restatement resolves freshness vs truth.
- Corrections via upsert or partition recompute, never blind appends.
- Label provisional vs final; monitor lag percentiles and watermark stalls.

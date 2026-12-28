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

## Deep dive — derivations, edge cases and decision rules

Let $D$ be the delay between event time and arrival, with distribution function $F(L) = P(D \le L)$. A watermark with allowed lateness $L$ publishes a window that is complete in expectation for a fraction $F(L)$ of events, so the expected missing mass is $1 - F(L)$, and the marginal value of extending lateness is the density $f(L)$: each extra hour buys completeness only in proportion to how many events actually arrive in that hour. State cost moves the other way. If windows are keyed and each key-window pair holds $s$ bytes of state, retained state grows roughly linearly in $L$ for a fixed key arrival rate, while completeness gains flatten once $L$ passes the bulk of the delay distribution. The optimal lateness is therefore where the business cost of the missing fraction equals the marginal state and restatement cost, which is a measurable crossing point, not a round number.

$$
\text{missing fraction} = 1 - F(L), \qquad S(L) \approx \kappa \, L \, s, \qquad \frac{d}{dL}\bigl[\text{completeness}\bigr] = f(L)
$$

where $\kappa$ is the rate at which new key-window state is created. Two subtleties hide inside $F$. First, delay is rarely independent of the metric: offline users, failing regions, and retrying clients are systematically different, so the missing $1 - F(L)$ is a biased sample, and early numbers can be wrong in direction, not just magnitude. Second, the watermark is a minimum across partitions, so the effective $F$ is governed by the slowest partition; one lagging shard sets completeness for the whole job.

**Second example (hypothetical).** Smart meters emit readings every 15 minutes, 12,000 events per second across a region, and measured delay is 80% within 5 minutes, 95% within 1 hour, 99% within 12 hours, and 99.8% within 3 days. A grid-balancing dashboard choosing $L = 1$ hour publishes figures missing about 5% of readings, concentrated in whichever districts lost connectivity — precisely the districts operators care about. Extending to 12 hours cuts missing mass to about 1% but multiplies retained window state roughly twelvefold for the affected key space and delays finality. Sensitivity check: if the event rate doubles to 24,000 per second, state $S(L)$ doubles at every $L$, so the same memory budget forces $L$ down or forces coarser keys (district instead of meter); if instead the delay tail halves because meters gain store-and-forward buffering, $F(1\text{h})$ rises toward 99% and the 1-hour policy becomes both fresh and nearly complete, showing that fixing the tail at the source beats buying state in the processor.

Edge cases beyond stalls and skew: events whose event time is legitimately in the future, such as scheduled meter readings or bookings, which must not drag the watermark; corrections that are not merely late but retractions, requiring the aggregate to support deletion rather than addition; daylight-saving transitions creating 23- and 25-hour local days, so daily windows keyed in local time have unequal lengths and restatement must respect that; allowed-lateness state expiring on processing-time TTLs that are misaligned with event-time windows after a long outage, dropping state before late data arrives; backfills replayed through a live job, where historical event times poison the watermark unless the replay is isolated; and duplicate late arrivals, where the correction path itself needs deduplication or the fix double-counts.

Decision rules: if the missing fraction is correlated with the metric, then publish provisional figures with a completeness indicator rather than bare numbers, because bias misleads more than noise. If $f(L)$ is tiny at the current bound while state is expensive, then stop extending streaming lateness and restate in batch, because the tail is cheaper to fix by recompute than by retained state. If one partition routinely sets the watermark, then fix or isolate that partition instead of raising global lateness, because the minimum operator makes everyone pay for the slowest input. If corrections include retractions, then choose recompute-from-raw or retractable aggregates over append-only sums, because additive state cannot un-count. If finality has legal or billing consequences, then define a hard close with an adjustments ledger, because an eternally restating number is not a number finance can book.

### Sources

- [Apache Flink — event time and watermarks](https://nightlies.apache.org/flink/flink-docs-stable/docs/concepts/time/)
- [Apache Beam programming guide — watermarks and allowed lateness](https://beam.apache.org/documentation/programming-guide/)

## Cheat sheet

- Separate event time, ingestion time, processing time — always store both timestamps.
- Watermark = completeness assertion; allowed lateness trades state for correctness.
- Measure the arrival-lag curve; derive restatement windows from it.
- Provisional streaming + authoritative batch restatement resolves freshness vs truth.
- Corrections via upsert or partition recompute, never blind appends.
- Label provisional vs final; monitor lag percentiles and watermark stalls.

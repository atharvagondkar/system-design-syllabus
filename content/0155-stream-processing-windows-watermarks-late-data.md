---
title: Stream processing: windows, watermarks, late data
group: 7 · Async & streaming
order: 155
---
# Stream processing: windows, watermarks, late data

## Definition
Stream processing computes aggregates over unbounded event streams by slicing them into windows: tumbling (fixed, non-overlapping), sliding (fixed length, advancing by a smaller step), session (gap-based), and global windows. Because events arrive out of order, a watermark is the processor's estimate that event time has progressed to a point T, meaning events with timestamps ≤ T are expected to be complete. Events arriving after the watermark passes their window's end are late data, handled by allowed lateness, side outputs, or dropping.

## Intuition
Counting orders per minute is easy if every order arrives instantly and in order. In reality a phone goes offline in a tunnel and uploads ten minutes later. Waiting forever for stragglers means results never emit; emitting immediately means results are wrong. Watermarks formalize the trade: emit when you believe the data is complete enough, and decide explicitly what late arrivals do — update the result, go to a side stream for correction, or get discarded.

## Diagram

```text
Events (event time) --> Window operator [10:00-10:05) --> aggregate
Watermark: "events before T are complete" -> window fires
Late event (after watermark): allowed lateness / side output / drop
Processing time vs event time: choose explicitly, state the bound.
```

## How it works / Formal theory
Distinguish event time (when it happened), ingestion time, and processing time (when the processor sees it). Correct aggregates use event time. A common watermark strategy tracks the maximum event timestamp seen and subtracts a bounded out-of-orderness delay:

```
watermark = max_event_time_seen - allowed_out_of_orderness
window [start, end) fires when watermark >= end
with allowed lateness L, state is kept until watermark >= end + L
```

Flink, Kafka Streams, and Beam/Dataflow all implement this model (the Dataflow model paper's "what/where/when/how" framing). Sliding windows of length W and slide S place each event in W/S windows, multiplying state. Session windows merge when events bridge the gap. Triggers decide emission: early firings (speculative results), on-time firing at the watermark, and late firings per late event. Accumulation mode decides whether late firings emit the full updated aggregate or just the delta. Idle sources are a classic stall: one silent partition holds back the combined watermark, so idleness detection (Flink's `withIdleness`) excludes quiet inputs after a timeout.

## Worked example
Hypothetical: a fraud feature counts transactions per card per 5-minute tumbling window. Mobile events lag up to 90 seconds, so allowed out-of-orderness is 90s and allowed lateness is 2 minutes. A transaction timestamped 10:03:20 arriving at 10:04:50 is on time for window [10:00,10:05) because the watermark (max seen 10:04:50 minus 90s = 10:03:20) has not passed 10:05. The window fires around 10:06:30 processing time. Another event for 10:04:10 arriving at 10:07:00 is late but within lateness (watermark < 10:07), so it triggers a late firing with the corrected count. One arriving at 10:09:00 is beyond lateness and goes to a side output for offline reconciliation. State cost: 2 million active cards × (window state ~100 bytes) ≈ 200 MB before replication and overhead — the reason window state lives in RocksDB, not heap.

Watermark generation can also be periodic (emitted every few hundred milliseconds based on the current maximum) or punctuated (emitted when a special marker event arrives). Periodic generation is the usual default because it bounds emission delay even when traffic is bursty; punctuated watermarks suit sources that embed explicit progress markers, such as batch files converted into events with end-of-batch records.

## Comparisons & trade-offs

| Window type | Use | State cost | Emission |
|---|---|---|---|
| Tumbling | Per-minute metrics | 1 window/event | Once per window |
| Sliding/hopping | Rolling 1h every 1m | W/S windows/event | Frequent, overlapping |
| Session | User activity bursts | Variable, merges | After gap of inactivity |
| Global + trigger | Running totals | Unbounded unless purged | Trigger-defined |

## Failure modes & traps
- Using processing time for business aggregates: a deploy backlog shifts events into the wrong minute and numbers become unreproducible on replay.
- Watermark held back by one idle partition, so no windows fire anywhere; add idleness timeouts.
- Allowed lateness set to hours "to be safe": state grows linearly and late firings surprise downstream consumers that assumed finality.
- Downstream sinks that cannot accept updates (append-only tables without keys) receiving late corrections as duplicate rows.
- Clock skew on producers writing future timestamps, dragging the watermark forward and making everyone else late.
- Sliding windows with W/S = 60 silently multiplying state and CPU by 60.

## Interview follow-ups
**Q1: How do you choose allowed out-of-orderness?** Measure the event-time lag distribution (arrival minus event timestamp) and pick a percentile, e.g. p99, balancing result latency against completeness; revisit as clients change.
**Q2: A window result must be final for billing. Late data policy?** Long allowed lateness plus a correction stream, or delay final emission; never silently drop billable events — route them to reconciliation.
**Q3: Why did all windows stop firing after adding a new source?** The combined watermark is the minimum across inputs; a new idle or backfilling source pins it. Use idleness detection and per-source watermarks.
**Q4: Tumbling vs hopping for "orders in the last hour, updated every minute"?** Hopping window 1h/1m, or a tumbling 1m aggregate plus a rolling sum; the latter is cheaper in state.

## Deep dive — derivations, edge cases and decision rules

A watermark is a probabilistic completeness claim, and it can be derived from the delay distribution. Let each event's delay $D = t_{\text{arrival}} - t_{\text{event}}$ have cumulative distribution $F$. With bounded out-of-orderness $B$, the watermark trails the maximum observed event time by $B$, so an event is late roughly when its delay exceeds $B$ plus the slack between its timestamp and its window's end. The fraction of events arriving late is therefore approximately $1 - F(B)$ for events near a window boundary — choosing $B$ is choosing a point on the delay CDF, and the cost of that choice is result latency: no window can fire until processing time reaches window end plus $B$. Completeness and latency are the same knob read from opposite sides.

$$
P(\text{late}) \approx 1 - F(B), \qquad \text{emission latency} \ge B, \qquad \text{state} \approx \text{keys} \times \frac{W + B + L}{S} \times \text{bytes per window}
$$

State size follows from how many windows per key must be retained simultaneously: a hopping window of length $W$ and slide $S$ keeps $W/S$ windows per key, and allowed lateness $L$ plus out-of-orderness $B$ extend retention of each window's state beyond its end. Session windows have a different derivation: state per key is proportional to the number of concurrent sessions, and merging means a single bridging event can combine two large session states, so worst-case per-event work is not constant. The combined watermark across parallel inputs is the minimum of per-input watermarks, which makes the *slowest* input — not the average — the latency determinant; with $n$ inputs, the probability that at least one is lagging grows with $n$, so large parallelism needs idleness handling as a correctness feature, not a tuning nicety.

**Second worked example (hypothetical).** A hypothetical ride-hailing surge feature counts ride requests per city zone in 1-minute tumbling windows, updated for a pricing model that tolerates 30 seconds of staleness. Measured delay: p50 2 s, p95 12 s, p99 45 s, p999 6 minutes (phones in tunnels). Setting $B = 12$ s (p95) fires windows about 12 s after window end but leaves roughly 5% of events late; with allowed lateness $L = 60$ s those late events emit corrections the pricing model can absorb. Setting $B = 45$ s (p99) cuts late events to ~1% but pushes every result 33 s later, violating the staleness budget — the correct answer is the smaller $B$ plus a correction path, not the "more correct" watermark. Sensitivity on state: 40,000 zones × 1 window × 64 bytes ≈ 2.6 MB, trivial; but switching to a hopping window of 10 minutes sliding every 10 seconds multiplies windows per key by 60, and retaining state through $B + L = 72$ s adds roughly 7 more window slots, taking state to about 170 MB per replica before RocksDB overhead — the window-shape decision dominates the state budget, not the key count.

Edge cases mostly involve watermarks being dragged by bad clocks or stalled inputs. One producer with a clock 10 minutes fast emits future timestamps that yank the watermark forward, making every honest event "late"; defences include clamping event times to arrival time plus a skew bound, or using per-source watermarks with sanity limits. The opposite failure — a partition that goes quiet at night — pins the minimum watermark and stops all firing until idleness detection excludes it, and when it resumes with old buffered events, they arrive massively late. Late firings create a downstream contract problem: sinks must distinguish first emission from correction, typically via upsert keys of (window, key) plus a version or accumulation mode, otherwise dashboards double-count. Finally, watermarks do not survive job restarts automatically in all systems; a restored job may reset its watermark and re-fire windows, so idempotent sinks matter here too.

Decision rules: pick $B$ from measured delay percentiles against an explicit latency budget — $B$ at p95–p99 of delay, never a round number guessed in a design doc — and re-measure quarterly as clients change. Set allowed lateness $L$ to cover the delay tail you intend to correct (e.g. to p999) only if downstream accepts updates; otherwise route late events to a side output with a named owner. Budget state with the formula above before choosing hopping windows, and prefer tumbling-plus-rolling-sum when $W/S > 20$. Configure idleness timeouts (e.g. 30–60 s) on every multi-input operator, clamp future timestamps to a few seconds of skew, and alert on watermark lag (processing time minus watermark) as a first-class SLI.

### Sources

- [Apache Flink documentation](https://nightlies.apache.org/flink/flink-docs-stable/)
- [Apache Beam programming guide](https://beam.apache.org/documentation/programming-guide/)

## Cheat sheet
- Watermark = max event time seen − bounded out-of-orderness.
- Window fires when watermark ≥ window end; state purged at end + allowed lateness.
- Event time for correctness; processing time only for operational metrics.
- Idle inputs stall the global watermark — configure idleness.
- Late data options: update (late firing), side output, drop — choose per consumer's ability to accept corrections.
- Sliding window state multiplier = window length / slide.

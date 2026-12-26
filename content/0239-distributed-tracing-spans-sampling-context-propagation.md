---
title: Distributed tracing: spans, sampling, context propagation
group: 12 · Observability
order: 239
---
# Distributed tracing: spans, sampling, context propagation

## Definition
Distributed tracing records one request's journey across services as a trace: a tree of spans, each span a timed operation (handler, RPC, query) with name, start/end, attributes, status, and parent span ID. Context propagation carries trace identity across process boundaries, standardised by W3C Trace Context (`traceparent` header: version, trace ID, parent span ID, flags). Sampling decides which traces are kept, because recording every span of every request at scale costs more than the traffic is worth. Traces answer 'where did this request's time go, and which dependency failed?' in systems where no single log contains the story.

## Intuition
In a monolith, a stack trace plus logs explain a slow request. Across fifteen services, each log shows a locally reasonable 50 ms, yet the user waited 3 seconds — the time hides in fan-out, queueing, retries, and one slow leaf. A trace waterfall makes structure visible: serial calls that could be parallel, N+1 query patterns, retry amplification, and the single span dominating the tail.

## Diagram

```
[Request] --> [Service A span] --> [Service B span] --> [DB span]
   traceparent header propagates IDs; sampling: head vs tail-based
```

## How it works / Formal theory
**Mechanics.** The entry service creates a trace ID (128-bit) and root span; each downstream call propagates `traceparent: 00-{trace_id}-{span_id}-01` (sampled flag) and baggage for cross-cutting key-values (tenant, feature flag — sparingly, baggage is propagated everywhere and can leak). Receivers create child spans; async hops (queues) propagate context in message headers, linking producer and consumer spans, sometimes as span links rather than parent-child when causality is many-to-one (batch processing). Span attributes follow OpenTelemetry semantic conventions (`http.route`, `db.system`, `rpc.service`) so queries work across services. Events within spans mark exceptions and milestones.

**Sampling.** Head-based: decide at trace start (e.g. 1% probability, or rate-limited per service) — cheap, consistent, but discards rare errors at the sampling rate. Tail-based: buffer all spans briefly in the collector, decide after seeing the whole trace — keep errors, slow traces (p99+), and a baseline sample; costs collector memory/CPU and requires all spans of a trace to reach the same collector (load-balancing by trace ID). Parent-based sampling respects upstream decisions so traces are not fragmented. Adaptive/rate-based sampling targets a spans/second budget per service so a traffic spike does not bankrupt the tracing backend.

**Volume maths.** Hypothetical: 50,000 requests/s, average 20 spans/trace, 1 KB/span → 1 GB/s, 86 TB/day unsampled. At 1% head sampling: 864 GB/day. Tail-based keeping 100% of errors (0.5% of traces) + slow 1% + 0.5% baseline ≈ 2% of traces but nearly all the interesting ones — the usual right trade. Retention days-to-weeks hot; traces are debugging data, not audit records.

**Analysis.** Waterfall per trace; aggregate span statistics (which operation contributes most to p99 across traces); service dependency graphs derived from span parentage; trace search by attributes (tenant, error, duration). Exemplars connect metric histograms to trace IDs. Continuous profiling complements traces for within-span CPU detail.

## Worked example
Hypothetical: search API p99 is 1.8 s against a 600 ms SLO. Aggregated span stats show `inventory-check` spans present in 40% of traces with p95 1.2 s. One exemplar waterfall reveals the search service calling inventory serially for each of 10 results (10 × ~120 ms) instead of one batch call — an N+1 across the network. Fix: batch endpoint plus parallel fan-out with a 300 ms deadline and partial-result fallback; modelled p99 contribution drops from ~1.2 s to ~150 ms. Sampling config that caught this: tail-based keeping traces over 1 s and all errors, plus 0.5% baseline — storage about 1.5% of full volume while retaining the tail that matters. Verification: p99 burn-rate alert clears and exemplar traces show the single batch span.

## Comparisons & trade-offs
| Sampling | Keeps errors/slow? | Cost | Complexity | Failure mode |
|---|---|---|---|---|
| Head probability 1% | 1% of them | Lowest | Low | Incident traces mostly discarded |
| Head rate-limited | Budget-bounded | Predictable | Low | Busy services crowd out quiet ones |
| Tail-based | Yes, by policy | Collector buffering | Higher; trace-ID routing | Buffer overflow during spikes |
| Parent-based | Inherits upstream | Low | Low | Bad upstream decision propagates |
| 100% | Everything | Prohibitive at scale | Low | Backend/cost collapse |

## Failure modes & traps
- **Not propagating context through queues/async jobs**, severing traces at exactly the hop where latency hides.
- **High-cardinality span names** (`GET /users/12345`) instead of route templates, breaking aggregation.
- **Sensitive data in span attributes/baggage** (tokens, PII) replicated to the tracing backend and every downstream service.
- **Head sampling at 0.1%** then wondering why no error traces exist during incidents.
- **Clock skew across hosts** making child spans appear to start before parents; use monotonic durations and NTP discipline, interpret small negative offsets as skew.
- **Instrumenting only HTTP edges**, leaving DB/cache/queue spans — usually the slow parts — invisible.

## Interview follow-ups
**Q: Head vs tail sampling?** A: Head decides upfront — cheap and simple, loses rare interesting traces. Tail buffers and decides with full information — keeps errors and slow traces, costs collector resources and trace-ID-consistent routing. Most mature setups use tail or a hybrid.

**Q: How does context cross a message queue?** A: Producer injects traceparent into message headers; consumer extracts it and creates a child span or a span link. Links suit batch/fan-in where one consumer span relates to many producers.

**Q: What belongs in baggage?** A: Small, non-sensitive routing context needed downstream (tenant tier, experiment ID). Baggage propagates to every hop and third parties if not stripped — never credentials or PII.

**Q: Traces vs logs for a failing request?** A: Trace localises which span/service and shows timing structure; logs filtered by trace_id explain why that span failed. Neither alone is sufficient.

**Q: How do you control tracing cost during a traffic spike?** A: Rate-based/adaptive sampling with a spans-per-second budget, tail policies that still prioritise errors, and collector backpressure that sheds baseline traces before error traces.

## Cheat sheet
- Trace = tree of spans; W3C traceparent propagates trace/span IDs; baggage sparingly, never secrets.
- Tail-based sampling keeps errors + slow + small baseline; head sampling loses the interesting traces.
- Volume: req/s × spans/trace × span size — do this maths before choosing 100%.
- Span names = route templates; attributes per OTel semantic conventions; exemplars link metrics→traces.
- Propagate through queues (headers/links) or the trace breaks where latency hides.

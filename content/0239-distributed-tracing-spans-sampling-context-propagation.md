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

## Deep dive — derivations, edge cases and decision rules

**Sampling probability and trace completeness.** Head-based sampling at fraction $q$ captures at least one of $n$ rare error traces with probability $1 - (1-q)^n$. For a bug affecting 20 requests per day and $q = 0.01$, capture probability is only about 18% per day, so most days produce zero evidence — the arithmetic behind "we could not reproduce it from traces". Tail-based sampling inverts this by deciding after the fact, but its cost is collector memory: buffering spans for a decision window $D$ seconds at span arrival rate $r_s$ with mean span size $b$ requires:

$$M \approx r_s \cdot D \cdot b$$

before indexing overhead, and all spans of a trace must land on the same collector, forcing load-balancing by trace ID and making hot traces a partitioning problem. Completeness is multiplicative too: if each of $h$ hops propagates context correctly with probability $p_h$, the fraction of end-to-end traces is $\prod p_h$; ten hops at 98% each yield only 82% complete traces, and the missing 18% are biased toward the newest or least-instrumented services — often the ones under investigation. Span-count growth matters similarly: fan-out to $k$ shards per request multiplies span volume by $k$ even when request rate is flat, so a sharding change is a tracing-cost change.

**Hypothetical second example.** Consider a hypothetical payments API at 8,000 requests per second, averaging 11 spans per trace of about 800 bytes. Unsampled volume is 88,000 spans per second, roughly 6 TB per day. Tail-based sampling with a 30-second decision window must buffer $88{,}000 \times 30 \times 800 \approx 2.1$ GB of raw spans per collector shard, before overhead — feasible, but only with trace-ID-consistent routing. Keeping all errors (0.3% of traces), all traces slower than 1 second (0.8%), and a 0.2% baseline retains about 1.3% of traces, around 80 GB per day. Sensitivity check: doubling the decision window to 60 seconds to catch slower async completions doubles buffer memory and delays error visibility by up to a minute, while halving the error rate (a successful reliability programme) barely reduces retained volume because the slow-trace policy dominates — sampling budgets must be set per policy, not as one global percentage.

**Edge cases beyond the usual list.** The sampled flag is client-controlled: a malicious or buggy client can set it on every request and force 100% retention, a cost-amplification attack that rate-based caps at the collector must override. Baggage accumulates across hops and can exceed header size limits, causing downstream proxies to reject requests for reasons unrelated to tracing intent. All-zero or malformed trace IDs from non-compliant clients collapse unrelated requests into one giant trace. Span attribute truncation silently drops the very field (a long SQL statement, a feature-flag set) needed for diagnosis. Batch consumers creating one span with thousands of links produce traces that no waterfall UI can render. Finally, retries create sibling spans that look like independent work unless attempt number is recorded, understating amplification.

**Decision rules.** If the events you care about are rarer than your head-sampling rate can capture, then use tail-based or error-biased sampling, because $1-(1-q)^n$ will otherwise hide them for days. If collector memory from $r_s D b$ exceeds budget, then shorten the decision window or pre-filter at the agent, because buffering is the true cost of tail decisions. If any hop is a queue or third-party API, then verify propagation there first, because completeness is a product and one zero breaks every trace. If clients can influence the sampled flag, then enforce a server-side spans-per-second cap regardless of flags, because retention must not be attacker-controlled. If fan-out width is growing, then budget tracing by spans per second per service, because request rate alone no longer predicts volume. If baggage is proposed for a new field, then require a size and sensitivity review, because baggage is broadcast to every downstream hop.

### Sources
- [W3C Trace Context Recommendation](https://www.w3.org/TR/trace-context/)
- [OpenTelemetry documentation: Sampling](https://opentelemetry.io/docs/concepts/sampling/)

## Cheat sheet
- Trace = tree of spans; W3C traceparent propagates trace/span IDs; baggage sparingly, never secrets.
- Tail-based sampling keeps errors + slow + small baseline; head sampling loses the interesting traces.
- Volume: req/s × spans/trace × span size — do this maths before choosing 100%.
- Span names = route templates; attributes per OTel semantic conventions; exemplars link metrics→traces.
- Propagate through queues (headers/links) or the trace breaks where latency hides.

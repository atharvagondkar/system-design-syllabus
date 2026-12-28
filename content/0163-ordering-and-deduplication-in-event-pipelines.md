---
title: Ordering and deduplication in event pipelines
group: 7 · Async & streaming
order: 163
---
# Ordering and deduplication in event pipelines

## Definition
Ordering guarantees define the sequence in which a consumer observes events — none, per-key, causal, or total — while deduplication ensures that an event delivered more than once (the normal consequence of retries and at-least-once delivery) affects downstream state only once. Together they answer the two questions every event pipeline must settle: in what order may I apply these, and have I already applied this one?

## Intuition
Networks retry, producers resend after timeouts unsure whether the first attempt landed, and consumers crash after processing but before committing offsets. Duplicates are therefore not an anomaly to prevent but a certainty to absorb. Similarly, global order across independent producers is physically meaningless; what matters is that related events — an order's lifecycle, an account's debits — apply in an order consistent with causality.

## Diagram

```
[Producer: key+seq+event_id] --> [Partition (per-key order)]
                                      |
                                      v
                          [Consumer: dedupe store + seq check]
                                      |
                                      v
                              [Idempotent sink]
```

## How it works / Formal theory
Ordering is bought with partitioning: same key, same partition, single-threaded consumption per partition gives per-key order. Sequence numbers per key let consumers detect gaps and duplicates and buffer out-of-order arrivals:

```
if seq == expected: apply, expected++
if seq < expected: duplicate -> drop
if seq > expected: gap -> buffer (bounded) or fetch missing
```

Deduplication mechanisms, weakest to strongest: idempotent producer (Kafka assigns producer ID + sequence per partition, broker drops retries within a session); consumer-side dedupe store keyed by event ID with TTL; idempotent sink writes (upsert by primary key, `INSERT ... ON CONFLICT DO NOTHING`); transactional consume-process-produce. Dedupe state size is rate × retention window: at 50,000 events/sec with 24-hour dedupe retention, that is 4.3 billion IDs — infeasible in memory, so windows are sized to the realistic redelivery horizon (minutes to hours) and backed by disk or a database with TTL. Bloom filters can pre-check membership cheaply, accepting false positives only if dropping a rare fresh event is tolerable — usually it is not, so they front an exact store. Exactly-once claims decompose into at-least-once delivery plus idempotent processing; there is no other honest construction across systems.

## Worked example
Hypothetical: a wallet service emits `DebitApplied` events keyed by account_id, each with a per-account sequence number and a UUID event ID. Consumers apply to a ledger table with a unique constraint on event_id and a check that sequence equals last_applied + 1. During a deploy, a consumer processes 3,000 events, crashes before committing offsets, and replays them: unique-constraint violations mark them duplicates, ledger unchanged. A producer retry sends sequence 881 twice; the second is dropped by sequence check. Sequence 883 arriving before 882 (rebalance moved partitions) is buffered for up to 5 seconds; 882 arrives from the old owner, both apply in order. If 882 never arrives, the buffer expires and an alert fires rather than silently applying 883 — a missing debit is worse than a delayed one.

## Comparisons & trade-offs

| Mechanism | Stops duplicates from | Cost | Limits |
|---|---|---|---|
| Idempotent producer | Producer retries in one session | Near zero | Not consumer crashes or app-level resends |
| Dedupe store (event ID + TTL) | Any redelivery within window | Storage rate × window | Window expiry re-admits old duplicates |
| Idempotent sink (upsert/unique key) | Reprocessing | Sink design constraint | Only final state protected |
| Per-key sequence numbers | Duplicates + detects gaps/reorder | Producer must sequence | Gap handling policy needed |
| Transactions (EOS) | Within one system (Kafka) | Throughput, complexity | Ends at system boundary |

## Failure modes & traps
- Dedupe window shorter than the maximum redelivery delay (a consumer down for a weekend replays Monday into an expired dedupe store).
- Event IDs generated per retry attempt instead of per logical event, defeating every dedupe layer.
- Assuming partition order survives consumer parallelism: processing a partition's messages on a thread pool reorders completion.
- Buffering out-of-order events unboundedly while waiting for a gap that will never fill.
- Total-order demands forcing a single partition and capping throughput for no business reason.
- Dedupe store as a single hot database table absorbing full event rate writes.

## Interview follow-ups
**Q1: Producer timed out and retried; did the event land twice?** Possibly — that ambiguity is fundamental. Idempotent producer handles broker-level retries; application-level retries need stable event IDs and consumer dedupe.
**Q2: How long should dedupe retention be?** Longer than the worst realistic redelivery: consumer downtime plus replay, producer retry horizon, and DLQ reprocessing delay. Size state as rate × window and tier it to disk.
**Q3: Per-key order but one key is hot. Trade-off?** Parallelism is capped by that key's rate; either accept it, or relax to sequence-number resequencing with salting and buffering.
**Q4: Is exactly-once delivery possible?** Not across independent systems in the general case; you compose at-least-once delivery with idempotent processing and call the effect exactly-once.

## Deep dive — derivations, edge cases and decision rules

### Why ordering and dedupe are one problem

Ordering and deduplication look separate but share a mechanism: a per-key sequence number converts both into comparisons against a single integer, the next expected sequence $e$. An arrival with sequence $s = e$ applies and increments $e$; $s < e$ is a duplicate or hopelessly late; $s > e$ reveals a gap of $s - e$ missing events. The state cost is $O(1)$ per key rather than $O(\text{rate} \times \text{window})$ for an event-ID store, which is why sequencing is so attractive where producers can be trusted to assign it. The catch is that $e$ must be updated atomically with applying the event; if the apply succeeds and the $e$ update is lost, redelivery re-applies, and if $e$ advances without the apply, the event is lost forever. That atomicity requirement pushes the design toward a transactional sink or a single database transaction covering state change plus sequence advance.

$$\text{state}_{\text{ID store}} = \alpha n b, \qquad \text{state}_{\text{sequence}} = O(1) \text{ per key}$$


Where sequence numbers are unavailable, dedupe state sizing is a multiplication problem with sharp edges. Storing $n$ event IDs of $b$ bytes each with index overhead factor $\alpha$ costs $\alpha n b$; a Bloom filter alternative costs about $1.44 \log_2(1/p)$ bits per element for false-positive rate $p$, so $p = 10^{-6}$ needs roughly 29 bits per ID — attractive, until you price a false positive as a silently dropped financial event.

### Second worked example (hypothetical)

Hypothetical: a ride-hailing pipeline emits trip-state events — requested, accepted, arrived, started, completed — keyed by trip_id, at 8,000 events/sec peak, and downstream billing must apply each transition once and in order. Each trip averages five events over 25 minutes, so live keys number about $8{,}000 \times 1{,}500 / 5 = 2.4$ million trips in flight. Per-key sequence state at 64 bytes per trip is roughly 154 MB, easily held in a partitioned store. Contrast an event-ID dedupe store with a 48-hour window: $8{,}000 \times 172{,}800 \approx 1.38$ billion IDs; at 100 bytes per entry with overhead that is about 138 GB and a write load equal to the full event rate. Sensitivity: shortening the window to 2 hours cuts state to about 5.8 GB but fails the Monday-morning replay scenario if consumers were down over a weekend — the window must exceed worst redelivery delay, not average delay. The design that survives review uses per-trip sequence numbers with atomic apply in the billing database, plus a 2-hour event-ID store as belt-and-braces for producer resends that mint new sequence numbers. Gap policy: buffer an out-of-order transition for up to 30 seconds, then park the trip to a repair queue rather than applying completed before started, because billing on a partial lifecycle creates refunds that cost more than delay.

### Edge cases and failure analysis

Sequence numbers break when a producer restarts and resets its counter, when two producer instances share a key without coordination, or when a key is reused after deletion and old buffered events meet a new incarnation — include an epoch or incarnation ID in the key. Reordering also hides inside the consumer: fetching in order but processing on a thread pool completes out of order, and committing offsets for completed work while an earlier message is still in flight loses it on crash. Dead-letter reprocessing is a self-inflicted duplicate source: replaying a DLQ days later re-enters events whose dedupe entries expired, so DLQ replay needs its own idempotency check at the sink.

### Decision rules

Demand per-key order only where a state machine actually requires it; total order caps throughput at one partition and should need written justification. Size dedupe retention to worst credible redelivery — consumer outage plus replay plus DLQ delay — and tier state to disk rather than shrinking the window. Buffer gaps with a bounded time and count, then escalate; never buffer unboundedly. Make the sink idempotent whenever the sink supports it, because it is the only layer that survives every upstream failure. Treat any exactly-once claim as a request to see the atomicity boundary: where exactly do offset commit and state change become atomic?

### Sources

- [Apache Kafka documentation](https://kafka.apache.org/documentation/)
- [PostgreSQL INSERT documentation](https://www.postgresql.org/docs/current/sql-insert.html)

## Cheat sheet
- Duplicates are certain under retries; absorb them, do not hope to prevent them.
- Per-key order = same key → same partition → sequential consumption.
- Stable event IDs + dedupe store/idempotent sink = exactly-once effect.
- Dedupe state = rate × retention window; size for worst redelivery delay.
- Per-key sequence numbers detect duplicates, gaps, and reordering in one mechanism.
- Parallel processing within a partition destroys completion order.

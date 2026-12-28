---
title: Transactional outbox and inbox patterns
group: 6 · Distributed systems theory
order: 133
---
# Transactional outbox and inbox patterns

> 6.2 Consensus & coordination · Priority P0

## Definition

The **transactional outbox** pattern solves dual-write inconsistency: instead of writing to a database and publishing an event as two separate operations (one can succeed without the other), the service writes business data and an outbox row describing the event in the *same* local transaction. A relay then publishes outbox rows to the broker and marks them sent. The **inbox** pattern is the consumer-side mirror: record processed message IDs in the same transaction as the handling logic, so redeliveries are detected and skipped. Together they deliver at-least-once publication with effectively-once processing.

## Intuition

The dual-write bug is silent and common: commit the order, crash before publishing OrderCreated, and downstream services never learn the order exists; or publish first, crash before commit, and downstream acts on an order that does not exist. No retry logic fixes the atomicity gap between two systems. The outbox moves the event into the one system that already gives atomicity — the local database transaction — and turns publication into a recoverable, repeatable relay step. Duplicates become possible; loss becomes impossible.

## Diagram

```text
Service txn: [write order + write outbox row] --atomic commit--> DB
Relay (poll or CDC) --> publish event --> Kafka/queue --> consumers
Inbox: consumer records message id in same txn as its effect (dedupe)
Kills dual-write inconsistency; delivery is at-least-once.
```

## How it works / Formal theory

Relay options: polling publisher (SELECT unpublished rows every 100 ms–1 s, publish, mark sent) — simple, adds latency and DB load; change data capture (Debezium reading the WAL) — low latency, no polling, more infrastructure. Ordering: publish in outbox insertion order per aggregate to preserve per-key ordering; use a monotonically increasing sequence. Cleanup: delete/archive published rows to keep the table small, with indexes on unpublished rows.

```
BEGIN;
  INSERT INTO orders (...);
  INSERT INTO outbox (aggregate_id, event_type, payload) VALUES (...);
COMMIT;
Relay: publish outbox rows in order -> broker ack -> mark published
Consumer inbox: BEGIN; INSERT INTO inbox(message_id) -- PK violation = duplicate, skip
                ... apply effects ...; COMMIT;
```

The inbox makes consumer processing idempotent at the transaction level: either the message ID and its effects commit together, or neither does, so a crash mid-processing safely replays. Combined guarantee: at-least-once delivery + idempotent consumption = effectively-once effects, without distributed transactions.

## Worked example (hypothetical)

Hypothetical: an orders service, 2,000 orders/sec, publishing to Kafka. Polling relay every 200 ms batches ~400 rows, publishes, marks sent; added event latency averages 100 ms, acceptable for downstream fulfilment. The relay crashes after publishing 300 of 400 rows but before marking them: on restart it republishes those 300 — duplicates downstream. Consumers with inbox tables keyed by event ID skip the duplicates in the same transaction as applying effects, so inventory decrements exactly once. Outbox growth: 2,000 rows/sec = 172M rows/day if never cleaned; a cleanup job deleting published rows older than an hour keeps the table near 7M rows worst-case, and a partial index on unpublished rows keeps polling fast. CDC relay would cut latency to tens of ms at the cost of operating Debezium/Kafka Connect.

## Comparisons & trade-offs

| Approach | Atomicity | Latency | Complexity | Risk |
| --- | --- | --- | --- | --- |
| Dual write (DB + publish) | None | Lowest | Low | Lost/phantom events |
| Outbox + polling relay | Local transaction | +100 ms–1 s | Low–medium | Duplicates (handled by inbox) |
| Outbox + CDC relay | Local transaction | Tens of ms | Medium–high | CDC pipeline operations |
| Distributed transaction (XA) | Full | High | High | Blocking, coupling |
| Listen-to-yourself (consume own events) | Via broker | Medium | Medium | Ordering/state rebuild care |

## Failure modes & traps

- Relay publishing out of order across aggregates when consumers assume per-aggregate order; sequence per aggregate key.
- Outbox table growing unbounded and polling queries slowing; index unpublished rows and clean up.
- Consumers without idempotency/inbox, so relay duplicates become double effects.
- Payload schema drift: outbox events are a public contract needing versioning like any API.
- Marking rows published before broker acknowledgement, reintroducing loss.

## Interview follow-ups

**Q: Why not publish then commit, with retries?** A: The crash window between the two systems cannot be closed by retries; either order can produce phantom or lost events.

**Q: Polling vs CDC relay?** A: Polling is simpler and usually enough; CDC gives lower latency and less DB load but adds pipeline operations.

**Q: Does outbox give exactly-once?** A: It gives at-least-once publication; exactly-once effects need idempotent/inbox consumers.

**Q: How preserve ordering?** A: Single relay publishing in insertion order, partition broker by aggregate ID, consumers process per key sequentially.

**Q: Inbox table growth?** A: Prune IDs older than the broker's redelivery horizon; the dedupe window only needs to cover possible duplicates.

Schema management for outbox events mirrors API versioning: additive changes are safe, removals and semantic changes need new event types or version fields, and consumers must tolerate unknown fields. Because outbox rows may sit unpublished during relay outages, deploy order matters — consumers that understand the new schema should ship before producers emit it. Retention of published rows also has a debugging benefit: keeping a day of outbox history lets operators replay events to a rebuilt consumer without returning to the source tables. Treat the outbox as an event log with a retention policy, not merely a transient queue.

## Deep dive — derivations, edge cases and decision rules

The outbox works because it reduces two atomicity domains to one. A dual write needs the conjunction "database commit $\land$ broker publish" to be atomic across systems that share no transaction manager; any crash between the two operations breaks the conjunction, and no ordering of the operations fixes it, because whichever runs second can be lost. Writing the event as a row inside the database transaction makes the conjunction local: commit implies the event exists durably, and publication becomes a separate at-least-once relay problem, which is solvable by retry. Formally the guarantee chain is

$$\text{commit} \Rightarrow \text{outbox row durable} \Rightarrow \text{eventually published} \Rightarrow \text{inbox dedupes} \Rightarrow \text{effect once}$$

where the middle implication is liveness (the relay must keep running) and the last is safety (the inbox insert and the effect commit atomically, so a duplicate delivery finds the message ID already present). Note what is not guaranteed: publication latency, and ordering across aggregates unless the relay and partitioning enforce it.

Relay throughput sizing is a queueing exercise. If events are generated at rate $\lambda$ and the relay publishes batches of size $B$ with per-batch cost $t_b$ (query, publish, mark), stability requires $\lambda t_b / B < 1$, and polling with interval $T$ adds average latency $T/2$ plus batch drain time. The outbox table itself is a write-ahead log with retention: at row size $s$ and retention $R$ seconds, steady-state size is $\lambda s R$ bytes before indexes, which is why cleanup policy is a capacity decision, not housekeeping.

**Second worked example (hypothetical).** A payments ledger service emits $350$ events/sec, each outbox row about $600$ bytes with payload and indexes. A polling relay every $500$ ms sees batches near $175$ rows; publish-plus-mark takes $40$ ms, so relay utilisation is $0.04/0.5 = 8\%$ and mean added latency is about $250$ ms. During a broker outage of $20$ minutes, the backlog grows to $350 \times 1200 = 420{,}000$ rows, roughly $250$ MB — harmless. The sensitivity appears at catch-up: if the relay can publish $5{,}000$ rows/sec, draining takes $420{,}000/(5{,}000-350) \approx 90$ seconds, during which consumers see events up to $20$ minutes stale; downstream fraud checks keyed on event time must tolerate that or use ledger timestamps, not arrival time. Switching to CDC relay cuts normal latency to tens of milliseconds but does not change the outage arithmetic — backlog is $\lambda \times \text{outage}$ regardless of relay type, so retention and disk headroom should be sized for the longest broker outage you intend to survive, say $4$ hours: $350 \times 14{,}400 \times 600 \approx 3$ GB.

Edge cases: marking rows published before broker acknowledgement reintroduces loss; marking after acknowledgement creates duplicates, which is the correct trade only if consumers truly dedupe. Multiple relay instances polling the same table need row claiming (`FOR UPDATE SKIP LOCKED` or partitioning by aggregate) or they will publish duplicates and possibly reorder per-aggregate events. Clock-based ordering of outbox rows is unsafe under concurrent transactions committing out of timestamp order; use a sequence assigned at insert, accepting gaps from rolled-back transactions. Inbox pruning before the broker's maximum redelivery horizon — including manual replay during incident recovery — silently converts duplicates back into double effects.

Decision rules: choose polling when added latency of $100$–$500$ ms is acceptable and $\lambda$ is below a few thousand/sec; choose CDC when latency must stay under about $50$ ms or polling load on the primary is measurable. Keep unpublished-row indexes partial, alert on oldest-unpublished age (for example $>60$ s) rather than row count, and size retention as $\lambda s R$ with $R$ covering replay debugging needs, typically $24$–$72$ hours. If a consumer cannot dedupe, the outbox alone does not make the pipeline safe — fix the consumer first.

### Sources

- [Transactional outbox pattern reference](https://microservices.io/patterns/data/transactional-outbox.html)
- [Debezium change data capture documentation](https://debezium.io/documentation/)## Cheat sheet

- Write data + outbox row in one local transaction; relay publishes at-least-once.
- Inbox: message ID + effects in one transaction; duplicates skipped.
- Polling relay simple (+~100 ms); CDC relay faster, more moving parts.
- Clean published rows; index unpublished; order per aggregate.

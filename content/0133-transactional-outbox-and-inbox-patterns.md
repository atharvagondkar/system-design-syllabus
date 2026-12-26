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

## Cheat sheet

- Write data + outbox row in one local transaction; relay publishes at-least-once.
- Inbox: message ID + effects in one transaction; duplicates skipped.
- Polling relay simple (+~100 ms); CDC relay faster, more moving parts.
- Clean published rows; index unpublished; order per aggregate.

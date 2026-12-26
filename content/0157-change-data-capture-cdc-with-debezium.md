---
title: Change data capture (CDC) with Debezium
group: 7 · Async & streaming
order: 157
---
# Change data capture (CDC) with Debezium

## Definition
Change data capture streams row-level inserts, updates, and deletes from a database's transaction log into an event system, so downstream consumers learn about changes without polling or dual-writing from application code. Debezium is the common open-source implementation: connectors read PostgreSQL's logical replication slot (WAL), MySQL's binlog, or MongoDB change streams, and publish change events, usually to Kafka, each carrying before/after row images, operation type, and source position (LSN or binlog offset).

## Intuition
The database already writes an ordered journal of every change for its own recovery. CDC taps that journal instead of asking applications to announce changes twice — once to the database, once to Kafka — where a crash between the two writes leaves them disagreeing. The log is the single source of truth, so the event stream inherits the database's commit order and atomicity.

## Diagram

```text
DB WAL/binlog --> Debezium connector --> Kafka topic (change events)
  snapshot first, then stream from LSN; op: c/u/d/r per row change
Consumers: search index, cache invalidation, warehouse, outbox relay
Watch: replication slot retains WAL if connector stalls (disk fills).
```

## How it works / Formal theory
For PostgreSQL, Debezium uses logical decoding (`wal_level=logical`) with a replication slot that retains WAL until the connector acknowledges it. An initial snapshot copies existing tables (with a consistent snapshot isolation level), then streaming takes over from the snapshot's LSN so no change is missed or duplicated beyond at-least-once redelivery. Each event looks like:

```
{ "op": "u", "before": {...}, "after": {...},
  "source": { "lsn": 12345678, "txId": 991, "table": "orders" },
  "ts_ms": 1735689600000 }
```

`op` is `c` create, `u` update, `d` delete, `r` snapshot read. Deletes need `REPLICA IDENTITY FULL` (or at least the primary key) to know which row vanished; otherwise only the key is available. Ordering is per-table commit order as published to a topic, typically keyed by primary key so per-row order survives partitioning. Schema changes propagate as schema-change events or via the schema registry; adding a column mid-stream must not crash consumers. The outbox pattern pairs with CDC: the application writes an event row in the same local transaction as the business change, and Debezium streams that table, giving atomic publish without distributed transactions. Throughput is bounded by single-threaded log decoding per connector in many setups, and large transactions emit their changes in a burst at commit.

## Worked example
Hypothetical: an orders table takes 8,000 writes/sec. Polling `WHERE updated_at > ?` every 5 seconds would scan and miss hard deletes, and rows updated twice between polls collapse into one. With Debezium, each change becomes a ~700-byte Kafka event: 8,000 × 700 B ≈ 5.6 MB/sec into a topic keyed by order_id. A search indexer consumes it and keeps an index within ~1 second of the database. The replication slot is monitored: if the connector stalls for an hour, retained WAL grows at the database's write rate — say 40 MB/sec of WAL — reaching 144 GB and threatening the primary's disk. Alerting on slot lag bytes, with a cap that drops the slot (forcing a re-snapshot) before disk exhaustion, is the safety valve.

## Comparisons & trade-offs

| Approach | Deletes seen | Ordering | Load on DB | Consistency |
|---|---|---|---|---|
| Log-based CDC (Debezium) | Yes | Commit order | WAL retention risk | Matches DB transactions |
| Polling updated_at | No (soft-delete only) | Approximate | Repeated scans | Misses intermediate states |
| Dual-write from app | Yes | App-defined | None | Crash window diverges |
| Triggers into audit table | Yes | Commit order | Write amplification | Good, but schema upkeep |
| Outbox + CDC | Yes, domain events | Commit order | Extra table writes | Atomic with business change |

## Failure modes & traps
- Replication slot left behind by a dead connector fills the primary's disk with retained WAL — the classic CDC outage.
- Snapshot of a huge table without throttling saturates I/O and replicas lag.
- Consumers assuming exactly-once: connector restarts redeliver events, so sinks must upsert by primary key and handle deletes idempotently.
- `REPLICA IDENTITY` left at default, so delete events lack the columns consumers need to clean up secondary indexes.
- DDL changes (column type change, rename) breaking decoding or downstream schemas if not coordinated.
- Publishing raw table changes as the public API, coupling every consumer to internal schema; prefer outbox domain events at boundaries.

## Interview follow-ups
**Q1: Why not dual-write to DB and Kafka from the service?** No atomicity across the two systems; a crash between writes loses or invents events. CDC or outbox makes the database transaction the atomic unit.
**Q2: How do you bootstrap a new consumer needing full state plus changes?** Snapshot-then-stream: Debezium's initial snapshot reads existing rows, then continues from the snapshot LSN; or the consumer reads a compacted topic / table dump and then applies the change stream from a known position.
**Q3: What is the biggest operational risk?** Slot WAL retention during connector downtime. Monitor lag bytes, alert early, and decide in advance when to drop the slot and re-snapshot.
**Q4: CDC events vs domain events — which to publish?** CDC for internal replication, indexing, and cache invalidation; curated domain events (often via outbox) for cross-team contracts.

## Cheat sheet
- Debezium reads WAL/binlog/change streams; events carry op (c/u/d/r), before/after, LSN.
- Snapshot first, then stream from snapshot position — no gap.
- Key topics by primary key for per-row ordering; delivery is at-least-once, sinks upsert.
- Deletes need REPLICA IDENTITY FULL or key-only handling.
- Monitor replication-slot lag; retained WAL can fill the primary disk.
- Outbox + CDC = atomic domain-event publishing without 2PC.

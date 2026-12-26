---
title: Location update ingestion at scale
group: 9 · Real-time & geo
order: 191
---
# Location update ingestion at scale

## Definition

Location update ingestion is the write path that accepts frequent position reports from phones, vehicles, or trackers, validates and deduplicates them, and maintains a queryable latest-position view plus, where needed, a historical trace. Each report typically carries device or driver ID, latitude, longitude, timestamp, accuracy radius, speed, heading, and a client sequence number. The defining tension is volume versus freshness: a fleet reporting every few seconds produces far more writes than reads, yet dispatch decisions need positions only seconds old. The system therefore separates ephemeral current state from durable history and treats most updates as replaceable rather than precious.

## Intuition

Think of a whiteboard showing where every courier is now, next to a filing cabinet of where they have been. The whiteboard is rewritten constantly and nobody mourns an erased intermediate scribble; the cabinet is append-only and consulted rarely for disputes, billing, or route replay. Ingestion design follows that split. If you force every GPS ping through the same durable, indexed, transactional store that serves history, you pay archival prices for data whose value decays in seconds. Coalescing, sampling, and TTL expiry are not optimisations bolted on later; they are the product semantics.

## Diagram

```
[Devices: GPS updates] --> [Gateway: auth, rate-limit] --> [Hot store]
                                  |  coalesce to latest      (by cell)
                                  +--> [Stream/history: Kafka]
```

## How it works / Formal theory

Clients adapt reporting rate to state: stationary devices report rarely or on significant-change events, moving vehicles every 3–10 seconds, and devices on an active trip more often than idle ones. The gateway authenticates, rate-limits per device, rejects impossible coordinates, and stamps server receive time because device clocks drift and can be spoofed. A stream processor or partitioned queue keyed by device ID preserves per-device ordering while allowing parallelism across devices.

Write coalescing collapses bursts: if three updates for one driver arrive within a window, only the newest reaches the hot store, because an older position can never again be the latest. The hot store is usually in-memory or a low-latency key-value/geo store (Redis GEO, a sharded in-memory map, DynamoDB with TTL) keyed by driver ID with a geohash or S2 cell for radius queries. Entries expire after, say, 30–120 seconds without refresh, so crashed apps disappear from dispatch automatically.

```
write_qps = active_devices / report_interval_seconds
hot_state_bytes ≈ active_devices × (id + lat/lon + ts + metadata)
staleness = now − last_update_ts   (dispatch usually needs < 10–30 s)
```

History takes a sampled or batched path: updates are appended to Kafka/Kinesis, then written in bulk to object storage or a time-series store, often downsampled to one point per 15–60 seconds. Sequence numbers plus timestamps resolve reordering from mobile retries; last-writer-wins by device timestamp, bounded by a sanity window against server time, is usually correct because positions are observations, not transactions. Backpressure policy matters: under overload, shed or coalesce location writes before shedding trip-state writes, and tell clients to lengthen intervals via a server-driven config or 429 with retry guidance.

## Worked example

Hypothetical: 200,000 active drivers report every 5 seconds, giving 40,000 writes/second. At roughly 100 bytes per compact update that is 4 MB/s ingress before overhead — trivial bandwidth, but 40,000 individual durable database writes per second with geo-index maintenance is not trivial. Hot state is tiny: 200,000 × ~150 bytes ≈ 30 MB plus index overhead, easily held in memory sharded by city or geohash prefix. If history keeps one point per driver per 30 seconds, archival writes fall to ~6,700/second, batchable into object storage. Dispatch reads, by contrast, might be a few thousand radius queries per second against the in-memory geo index. The arithmetic shows the design centre: absorb writes cheaply, keep current state in RAM, archive lazily.

## Comparisons & trade-offs

| Option | Strengths | Costs / when it loses |
|---|---|---|
| In-memory geo store + TTL | Microsecond–millisecond radius queries; expiry is free | State lost on restart until devices re-report; needs sharding |
| Relational DB with PostGIS | Durable, rich spatial queries, familiar ops | Write amplification and index churn at tens of thousands of updates/s |
| Kafka + stream processor front door | Absorbs bursts, replayable, decouples consumers | Adds seconds of latency if misconfigured; ordering only per partition key |
| Client-side adaptive sampling | Cuts volume at source, saves battery | Stale positions for slow movers; logic duplicated across app versions |

## Failure modes & traps

- Treating every ping as durable truth, then discovering the primary database is the bottleneck for a data stream whose value expires in seconds.
- Trusting device timestamps for ordering, so a phone with a clock set an hour ahead wins last-writer-wins forever; bound device time against server receive time.
- No TTL on latest position, so drivers whose apps crashed hours ago still appear available for dispatch.
- Partitioning the stream by city instead of device, creating a hot partition for the largest metro and breaking per-device ordering during rebalancing.
- Ignoring accuracy radius: a 500 m-accuracy fix in a dense downtown grid is nearly useless for pickup matching and should be filtered or down-weighted.
- Retry storms after a tunnel or outage, when thousands of buffered updates arrive at once and are processed as if current; coalesce by timestamp on arrival.

## Interview follow-ups

**Q1. How do you handle out-of-order updates?** Per-device sequence numbers and device timestamps, applied as last-writer-wins only if newer than stored state and within a sanity window of server time; older arrivals update history but never the hot view.

**Q2. What happens when the hot store restarts?** Positions rebuild within one or two reporting intervals as devices re-report; dispatch degrades briefly rather than reading stale durable data, which is the right failure shape for ephemeral state.

**Q3. How do you cut write volume without hurting dispatch?** Adaptive intervals by speed and trip state, significant-change triggers, server-driven interval config, and coalescing bursts so only the newest update per device is applied.

**Q4. Where does history live and why separate it?** Sampled appends to object storage or a time-series store via a stream, because replay, billing, and dispute queries are rare, scan-shaped, and latency-tolerant, unlike dispatch reads.

## Cheat sheet

- write_qps = active_devices / interval; 200k drivers @ 5 s = 40k writes/s.
- Hot latest-position state is small (tens of MB per 200k devices); keep it in memory with 30–120 s TTL.
- Coalesce bursts per device; only the newest position can be current.
- Order by device sequence/timestamp bounded against server time; never trust device clocks unbounded.
- Archive sampled history (e.g. 1 point/30 s) to object storage via Kafka/Kinesis.

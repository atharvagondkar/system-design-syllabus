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

## Deep dive — derivations, edge cases and decision rules

Ingestion sizing is a product of three terms that teams often conflate: devices $D$, report interval $i$, and bytes per report $b$ give write rate $D/i$ and ingress $Db/i$, but the durable-write cost depends on what fraction survives coalescing and sampling. If the hot store keeps only the latest position and history keeps one point per $s$ seconds, archival write rate is $D/s$ regardless of $i$, so shortening the report interval improves freshness without proportionally raising storage cost — provided coalescing happens before the durable path. Freshness itself decomposes into client interval, network delay, queueing delay, and processing delay; under overload, queueing dominates, and by Little's law the backlog $L = \lambda W$ grows with arrival rate $\lambda$ and waiting time $W$, so a pipeline that falls behind does not merely deliver late positions, it delivers positions whose age grows until load shedding intervenes:

$$\text{write rate} = \frac{D}{i}, \qquad \text{archive rate} = \frac{D}{s}, \qquad L = \lambda W$$

Per-device ordering through a partitioned stream caps parallelism at the partition count for hot devices but, more importantly, means rebalancing pauses consumption for moved partitions; during those pauses positions age in the queue, so partition count and rebalance behaviour are freshness parameters, not just throughput parameters. Accuracy weighting belongs in the same analysis: a fix with accuracy radius $a$ should be treated as a disc, not a point, and dispatch logic that ignores $a$ will confidently match drivers who may be several streets away.

**Second hypothetical example.** Suppose a bus fleet operator tracks 85,000 vehicles reporting every 8 seconds while moving and every 60 seconds while parked, with 70% moving at peak. Peak write rate is $59{,}500/8 + 25{,}500/60 \approx 7{,}440 + 425 \approx 7{,}900$ updates per second; at 120 bytes each, ingress is under 1 MB/s. Hot state at 200 bytes per vehicle is about 17 MB plus index overhead. History sampled to one point per 45 seconds per moving vehicle is about 1,320 archival writes per second, batchable into object storage. Sensitivity check: if report interval halves to 4 seconds for moving vehicles to sharpen arrival predictions, write rate roughly doubles to about 15,300 per second and ingress to about 1.8 MB/s, while archival rate is unchanged if sampling stays at 45 seconds — freshness is bought with gateway and hot-store capacity only; if instead fleet size doubles to 170,000 vehicles at the original intervals, every term doubles, including hot state to about 34 MB, which remains small, showing that device count stresses throughput long before it stresses memory.

Edge cases include spoofed and impossible movement: a vehicle apparently teleporting 50 km between reports signals GPS error, clock manipulation, or account sharing, and ingestion should quarantine rather than overwrite good state. Buffered uploads after tunnels arrive as bursts of old points that must update history without displacing the current hot position. Roaming and SIM changes can duplicate a device identity, producing two streams for one vehicle that interleave into apparent oscillation. Timezone and daylight-saving errors in client timestamps corrupt history ordering even when hot state, ordered by sequence, stays correct. Finally, regulatory retention may require keeping traces that product design would happily sample away, so sampling policy is a compliance decision as well as a cost decision.

Decision rules: if freshness requirements tighten, then shorten report intervals and coalesce before durable writes, because archive cost need not follow report rate. If queueing delay appears in freshness metrics, then shed or coalesce location writes before trip-state writes, because stale positions are replaceable and trip events are not. If accuracy radius exceeds the matching tolerance, then down-weight or reject the fix for dispatch while still archiving it, because a precise-looking wrong point is worse than an honest uncertain one. If device clocks cannot be trusted, then order hot state by sequence and server receipt bounds, because a single skewed clock otherwise wins last-writer-wins indefinitely.

### Sources
- [Apache Kafka documentation](https://kafka.apache.org/documentation/)
- [Amazon DynamoDB Time to Live documentation](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/TTL.html)

## Cheat sheet

- write_qps = active_devices / interval; 200k drivers @ 5 s = 40k writes/s.
- Hot latest-position state is small (tens of MB per 200k devices); keep it in memory with 30–120 s TTL.
- Coalesce bursts per device; only the newest position can be current.
- Order by device sequence/timestamp bounded against server time; never trust device clocks unbounded.
- Archive sampled history (e.g. 1 point/30 s) to object storage via Kafka/Kinesis.

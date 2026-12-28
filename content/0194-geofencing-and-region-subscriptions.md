---
title: Geofencing and region subscriptions
group: 9 · Real-time & geo
order: 194
---
# Geofencing and region subscriptions

## Definition

Geofencing is detecting when a device enters, exits, or dwells within a virtual boundary — a circle, polygon, or administrative region — and triggering an action or subscription update. Region subscriptions generalise this: a client or service registers interest in events within an area (new orders near a courier, price changes in a zone, alerts for a neighbourhood) and the system delivers matching events without the subscriber polling. Both invert the proximity query: instead of asking what is near me now, the system continuously watches moving points against registered regions.

## Intuition

Polling asks the same question thousands of times to hear 'nothing changed' almost every time; geofencing registers the question once and pays only when the answer flips. The hard part is that boundaries are where reality is fuzzy: GPS jitter near an edge makes a stationary phone appear to hop in and out, so enter/exit detection needs hysteresis, dwell time, and accuracy awareness, or users get notification spam from standing still.

## Diagram

```
[Location updates] --> [Cell index: candidate fences] --> [Point-in-polygon]
                                                              |
                                          enter/exit + dwell -+--> [Events]
```

## How it works / Formal theory

On-device geofencing uses OS services (Android GeofencingClient, iOS region monitoring) that watch significant location changes with low power, but platforms cap registered regions (commonly 20 on iOS, 100 on Android) and trigger latency can be minutes. Server-side geofencing evaluates streamed positions against stored fences, scaling to millions of fences with spatial indexing: fences are indexed by the geohash/S2/H3 cells they cover, so a position update only tests fences registered in its cell and neighbours.

```
candidates = fences indexed under cell(point) ∪ neighbour cells
state machine per (device, fence): OUTSIDE → ENTER → INSIDE → EXIT
hysteresis: enter at radius r, exit at r + margin (e.g. +50–100 m or +20%)
dwell: fire only after T seconds continuously inside
```

Point-in-polygon tests (ray casting, winding) run only on candidates, not all fences. State is kept per device-fence pair that is currently inside or near; everything else is implicitly outside, which keeps state proportional to active overlaps rather than the cross product. Region subscriptions for events invert again: publishers emit events with locations, subscribers register areas, and a spatial index over subscription regions finds matches per event — the same cell-index trick with roles swapped.

Delivery semantics need care: enter/exit events should carry fence ID, timestamp, and a sequence or state version so consumers can deduplicate retries and reconcile missed events by querying current state. Privacy and battery argue for coarse cells and on-device evaluation where possible; server-side evaluation sees continuous location, which is sensitive data requiring retention limits and consent.

## Worked example

Hypothetical: a logistics platform tracks 50,000 vehicles against 20,000 customer-site fences, with position updates every 10 seconds — 5,000 updates/second. Testing every fence per update would be 100 million point-in-polygon tests per second; indexing fences by H3 cells reduces candidates per update to a handful, so the same workload is a few tens of thousands of cheap tests per second on a small service. Adding 75 m exit hysteresis and a 60-second dwell requirement eliminates most boundary flapping for vehicles parked at a site edge. Arrival notifications then fire once per genuine visit, which is what customers actually wanted from the feature.

## Comparisons & trade-offs

| Option | Strengths | Costs / when it loses |
|---|---|---|
| On-device OS geofences | Battery-efficient, private, works offline-ish | Region caps (20 iOS / 100 Android), minute-scale latency, OS quirks |
| Server-side evaluation | Unlimited fences, consistent logic, rich polygons | Continuous location upload: battery, bandwidth, privacy burden |
| Polling proximity API | Simple, stateless, easy to reason about | Wasted requests, latency equal to poll interval, thundering herds |
| Cell-indexed subscriptions | Scales to millions of regions; pay per event | Index maintenance when regions change; boundary cells need care |

## Failure modes & traps

- No hysteresis or dwell, so GPS jitter at a fence edge generates enter/exit spam and duplicate notifications for a stationary device.
- Indexing fences only by centroid cell, missing large polygons whose area covers cells far from their centre; index every covered cell or use a proper spatial tree.
- Keeping state for every device-fence pair instead of only active overlaps, turning state storage into a cross product that explodes combinatorially.
- Assuming OS geofence triggers are prompt; background limits and Doze/App Standby can delay them by minutes, breaking time-sensitive use cases.
- Delivering enter/exit events without versioning, so a retried or reordered event leaves consumers believing a vehicle is inside after it left.
- Collecting continuous precise location server-side when coarse on-device checks would do, creating privacy and compliance exposure for marginal accuracy.

## Interview follow-ups

**Q1. How do you scale to millions of fences?** Index fences by the spatial cells they cover so each position update tests only candidate fences in its cell neighbourhood, and store state only for active overlaps.

**Q2. How do you stop boundary flapping?** Separate enter and exit radii (hysteresis), require dwell time, and ignore fixes whose accuracy radius straddles the boundary.

**Q3. On-device or server-side?** On-device for battery, privacy, and few fences; server-side for many/complex fences, consistent behaviour, and when positions already stream for other reasons.

**Q4. What if an exit event is lost?** Events carry state versions and consumers can reconcile against current-state queries; design triggers as state transitions, not fire-and-forget messages.

## Deep dive — derivations, edge cases and decision rules

Server-side geofencing cost is set by candidate generation, not by the total fence count, provided fences are indexed by every cell they cover. Suppose devices emit updates at aggregate rate $U$ per second, each update tests $m$ candidate fences, and a point-in-polygon test costs $c$ seconds. CPU demand is approximately $U m c$, while state storage is proportional to active device-fence overlaps $A$, not devices times fences. The design lever is cell size: smaller cells reduce $m$ for small fences but increase index entries for large polygons, because a fence covering area $F$ touches about $F/a$ cells of area $a$, plus boundary cells. There is therefore an optimum where candidate tests saved balance index fan-out and update cost when fences move or are edited. GPS uncertainty changes the geometry too: a fix is a disc of radius $r_{acc}$, not a point, so a principled trigger asks whether the disc is confidently inside, confidently outside, or straddling the boundary. Treating straddling fixes as no-decision is cheaper than emitting events that must later be retracted.

$$
CPU \approx U \cdot m \cdot c, \qquad
index\ entries \approx \sum_{fences} \frac{area_f}{a}, \qquad
P(\text{false flip}) \uparrow \text{ as } \frac{\sigma_{GPS}}{hysteresis} \uparrow
$$

Hysteresis sizing follows from error statistics. If positional error along the boundary normal has standard deviation $\sigma$, an exit margin of $2\sigma$ to $3\sigma$ makes a stationary device just inside the fence unlikely to report outside, at the price of delaying genuine exits by margin divided by speed. Dwell time similarly trades detection latency against false arrivals: requiring $T$ seconds inside filters drive-throughs shorter than $T$, which is desirable for site arrival but wrong for a toll gantry or safety zone where brief presence matters.

**Second hypothetical example.** Hypothetical: a fleet of 8,000 scooters reports every 15 seconds, giving $U \approx 533$ updates/s against 3,000 depot and customer fences. With cell indexing, $m$ averages 6 candidates and each test costs 2 microseconds, so geometry uses about $533 \times 6 \times 2\,\mu s \approx 6.4$ ms of CPU per second — trivial; the real load is ingestion, state writes, and event delivery. If reporting interval halves to 7.5 seconds, $U$ doubles and so does every downstream cost, while detection latency only improves by a few seconds. Sensitivity in the other direction: if one city-centre cell contains 400 overlapping delivery-zone fences, $m$ for updates there jumps to 400 and that shard needs roughly 67 times the geometry CPU of an average cell, so hot-cell splitting or fence-tiering matters more than global averages. Doubling fence radius quadruples covered area and index entries, another reason large fences deserve coarser cells.

Further edge cases: fences crossing the antimeridian, where longitude wraps and naive bounding boxes span the planet; polygons with holes, such as a campus excluding a public road through it; devices that go offline inside a fence and reconnect outside, producing an exit with no observed crossing; clock skew making dwell calculations negative; and fence edits while devices are inside, where shrinking a boundary should arguably emit exits but may instead strand state forever. Region subscriptions add their own traps: a subscriber interested in a whole country receives a firehose, and overlapping subscriptions from the same client duplicate events unless deduplicated by event ID. Privacy regulation may also require that precise traces be discarded after transition detection, constraining debugging.

Decision rules: if fence count per device is within OS caps and latency of minutes is acceptable, then use on-device geofencing because battery and privacy costs are lowest. If fences number in the thousands or change frequently, then evaluate server-side with cell indexing because OS registration churn becomes the bottleneck. If $\sigma_{GPS}$ is comparable to fence radius, then enlarge hysteresis and dwell or abandon precise enter/exit semantics, because the sensor cannot support the promise. If a fence is huge relative to cell size, then index it at a coarser resolution or in a separate large-fence list, because per-cell replication explodes. If consumers act irreversibly on entry, then require dwell plus accuracy gating, because a false enter is costlier than a late one.

### Sources

- [Android geofencing guide](https://developer.android.com/training/location/geofencing)
- [Apple Core Location region monitoring](https://developer.apple.com/documentation/corelocation/monitoring-the-user-s-location)

## Cheat sheet

- Invert the query: register regions once, pay on transitions, not polls.
- Index fences by covered geohash/S2/H3 cells; test only candidates per update.
- Hysteresis (exit radius > enter radius) + dwell time kills GPS-jitter flapping.
- OS caps: ~20 regions iOS, ~100 Android; trigger latency can be minutes.
- State ∝ active overlaps, never devices × fences.

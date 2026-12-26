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

## Cheat sheet

- Invert the query: register regions once, pay on transitions, not polls.
- Index fences by covered geohash/S2/H3 cells; test only candidates per update.
- Hysteresis (exit radius > enter radius) + dwell time kills GPS-jitter flapping.
- OS caps: ~20 regions iOS, ~100 Android; trigger latency can be minutes.
- State ∝ active overlaps, never devices × fences.

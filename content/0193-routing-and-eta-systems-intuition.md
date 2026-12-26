---
title: Routing and ETA systems intuition
group: 9 · Real-time & geo
order: 193
---
# Routing and ETA systems intuition

## Definition

Routing finds a path through a road-network graph minimising travel time or distance; ETA estimation predicts how long traversing that path will take given current and forecast conditions. The graph's nodes are intersections and its edges are road segments with length, speed limits, turn restrictions, and time-dependent speeds from historical profiles and live probe data. Production systems separate the mostly static graph problem, solved with contraction hierarchies or similar speedups, from the dynamic traffic problem, solved by continuously updating edge weights and re-running or adjusting route computation.

## Intuition

A road map as a graph has millions of nodes, so naive shortest-path search per request is far too slow; the trick is to precompute shortcuts offline so online queries touch a tiny fraction of the network. ETA is then less about geometry than about speeds: the same 8 km route is twelve minutes at dawn and thirty-five in the evening peak. Routing answers which roads; traffic data answers how fast they are moving right now, and the second answer decays within minutes.

## Diagram

```
[Road graph: edges + live speeds] --> [Routing: contraction hierarchies]
                                              |
[Probe traffic] --> [Edge-weight updates] ----+--> [Route + ETA]
```

## How it works / Formal theory

Dijkstra's algorithm settles nodes in order of distance and is correct but explores much of the graph; A* adds a heuristic (straight-line distance at max speed) to focus search toward the target. Contraction hierarchies (CH) preprocess the graph by ordering nodes by importance and adding shortcut edges that bypass contracted nodes, so queries run a bidirectional Dijkstra over a sparse upward graph and answer continental routes in milliseconds. Customisable CH separates topology preprocessing from metric customisation, letting traffic weights change without redoing the full hierarchy. Alternatives include hub labels, transit-node routing, and multi-level Dijkstra partitioning the graph into cells with boundary shortcuts.

```
route_time = Σ_edges length_e / speed_e(departure_time_at_e)
ETA error sources: speed estimate error, route non-compliance, incidents, signals
probe coverage needed: enough traversals per segment per time bucket
```

Edge speeds come from probe vehicles and phones (map-matched GPS traces), loop detectors, and historical profiles by segment, day type, and time bucket. Live speeds are blended with historical priors weighted by sample count and recency, then smoothed so ETAs do not jitter. Time-dependent routing accounts for speeds changing during the trip: entering a segment later means using a later bucket, and the FIFO property (leaving later cannot arrive earlier) keeps Dijkstra-like algorithms valid.

Serving architecture: graph tiles or regional graph shards in memory on routing servers, traffic layer updated every 1–5 minutes as edge-weight deltas, matrix APIs computing many-to-many times for dispatch using the same machinery, and isochrone or snap-to-road services sharing the graph. Map matching — snapping noisy GPS to the correct road and direction — feeds both probe speeds and navigation progress.

## Worked example

Hypothetical: a city graph has 800,000 nodes and 2 million directed edges. Plain Dijkstra might settle hundreds of thousands of nodes per query, taking hundreds of milliseconds to seconds — too slow at 2,000 route requests/second. With contraction hierarchies, a query settles perhaps a few thousand nodes and returns in 1–5 ms, so a modest fleet of in-memory routing servers handles the load. For ETA, suppose the chosen route is 9 km: historical profile says 24 minutes at 18:00, live probes show speeds 20% below profile on two arterials, so the blended estimate becomes ~28 minutes. Displaying a range or rounding to whole minutes acknowledges that the last digit is fiction.

## Comparisons & trade-offs

| Option | Strengths | Costs / when it loses |
|---|---|---|
| Dijkstra / A* on raw graph | Simple, exact, easy to update weights | Too slow per query on city-scale graphs at high QPS |
| Contraction hierarchies | Millisecond queries, proven at continental scale | Preprocessing cost; weight changes need customisable variant |
| Historical speed profiles only | Stable ETAs, no probe pipeline needed | Blind to incidents, weather, events; systematically wrong on bad days |
| Live probe blending | Reacts to congestion and incidents within minutes | Sparse coverage on minor roads; noisy without smoothing and priors |

## Failure modes & traps

- Quoting ETA to the second or minute with false precision, then eroding trust when normal variance makes the prediction look broken.
- Using free-flow speed limits as edge weights, producing ETAs that are optimistic every rush hour and useless for dispatch promises.
- Forgetting turn restrictions, one-ways, and vehicle constraints (height, weight, hazmat), so routes are legal for cars but not for the truck being dispatched.
- Map-matching errors on parallel frontage roads or stacked highways, poisoning probe speeds for both roads with each other's traffic.
- Recomputing full hierarchies on every traffic update instead of separating topology from metric customisation.
- Optimising the single fastest route for every driver simultaneously, herding everyone onto the same side street and creating the congestion the router was avoiding.

## Interview follow-ups

**Q1. Why not run Dijkstra per request?** On million-node graphs it settles too many nodes for millisecond budgets at high QPS; CH or similar preprocessing adds shortcuts so queries touch a small upward subgraph.

**Q2. How is ETA different from routing?** Routing picks the path minimising predicted time; ETA is that prediction, driven mainly by time-dependent edge speeds from historical profiles blended with live probes.

**Q3. How do you handle a road closure mid-trip?** Mark edges impassable in the traffic layer, invalidate affected routes, and re-route active trips whose remaining path uses the closure, with hysteresis to avoid flapping.

**Q4. What data quality issue hurts most?** Sparse or mis-matched probe data on minor roads; mitigate with historical priors, sample-count weighting, and smoothing across adjacent segments and time buckets.

## Cheat sheet

- Graph: intersections = nodes, segments = directed edges with time-dependent speeds.
- CH preprocessing → millisecond continental queries; customisable CH separates topology from traffic weights.
- route_time = Σ length/speed at entry time; FIFO property keeps search valid.
- Blend live probes with historical priors by sample count and recency; smooth to avoid ETA jitter.
- Map matching quality bounds both probe speeds and navigation correctness.

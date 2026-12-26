---
title: Proximity search design (nearby places/drivers)
group: 9 · Real-time & geo
order: 190
---
# Proximity search design (nearby places/drivers)

## Definition
Proximity search finds nearby entities — restaurants, drivers, stores, other users — within a radius or the nearest K, ranked by distance and other signals, under latency budgets of tens of milliseconds. Static places (restaurants) are indexed once and queried many times; dynamic entities (drivers) update location every few seconds, so the index must absorb constant writes while serving queries.

## Intuition
"Nearby" is a filter, not the product: users want the best nearby option that is open, available, and reachable, not merely the geometrically closest. The system therefore has two stages — geospatial candidate generation (fast, approximate) and ranking/filtering (exact distance, availability, rating, ETA) — and the interesting scaling problems differ for static versus moving inventories.

## Diagram

```
[Query point + radius] --> [Geo index: candidate cells]
                                  |
                                  v
                    [Exact distance filter] --> [Rank: dist/ETA/rating]
```

## How it works / Formal theory
Static places: store in PostGIS/Elasticsearch with geo index, or precompute H3/geohash cell membership; query expands rings until enough candidates found. Dynamic drivers: partition by geography (city/region shards), each shard holds driver locations in memory (Redis GEO or custom cell map: cell_id → set of driver IDs, plus driver → location/status). Location updates arrive every 3–5 seconds per driver, throttled and sent only on meaningful movement; updates write to the cell structure and expire via TTL if a driver goes silent.

```
query: cells = ring(center_cell, radius)  # expand until >= K candidates or max radius
       candidates = union(drivers in cells, status=available)
       rank by ETA (road network) not straight-line distance, then rating/price
write load = active_drivers / update_interval
```

Nearest-K with expanding rings must handle sparse areas (expand far) and dense areas (stop early, cap candidates). Ranking by ETA requires a routing/ETA service or precomputed travel-time estimates; straight-line distance misranks across rivers/highways. Caching helps static search (popular areas, category filters) with TTLs; dynamic search caches little beyond cell structures. Load balancing by geography creates hot shards in dense downtowns; subdivide hot cells or shard by cell hash within a city.

## Worked example
Hypothetical: ride-hailing in a metro with 50,000 online drivers updating every 4 seconds: 12,500 location writes/sec. Sharded by H3 resolution-7 cells (~5.16 km²) across 20 nodes, each node handles ~625 writes/sec and queries for its cells. A rider request searches the rider's cell plus ring 1 (7 cells, covering roughly 2–3 km); in dense areas that yields 100+ available drivers, capped to nearest 50 by straight-line distance, then ETA-ranked via a routing matrix call for the top 10. In sparse suburbs the ring expands to radius 3–4 until at least 5 drivers found or 10 km reached. Driver state TTL of 15 seconds removes crashed/offline drivers automatically. Places search in the same app (pickup points, restaurants): 2 million static venues in Elasticsearch, geo-distance filter plus text relevance, cached by cell+category for hot areas.

Query patterns vary by product surface: map viewport search sends a bounding box rather than a centre and radius, and results should cluster at low zoom instead of returning thousands of pins. Supporting both shapes — radius search for lists, bounding-box with clustering for maps — over the same cell index avoids maintaining two systems. Result pagination must also be stable as the user pans, which argues for deterministic ordering by distance then ID within a query snapshot.

## Comparisons & trade-offs

| Aspect | Static places | Dynamic drivers |
|---|---|---|
| Update rate | Rare (open/close, edits) | Every 3–5s per entity |
| Index | PostGIS/Elasticsearch, disk | In-memory cell maps, sharded by geo |
| Caching | Effective (cell+query) | Minimal; data churns |
| Ranking | Distance, rating, relevance | ETA, availability, fairness |
| Freshness need | Minutes | Seconds; TTL expiry |
| Scaling axis | Query volume | Write volume + query volume |

## Failure modes & traps
- Ranking by straight-line distance where road topology dominates (rivers, highways, one-ways).
- Fixed search radius returning zero results in sparse areas or thousands downtown; expand adaptively.
- Location update storms: every driver every second with no throttling or movement filter.
- Stale drivers dispatched because expiry/TTL was not enforced.
- Hot geographic shards downtown while suburban shards idle.
- Privacy: precise driver/user location exposed via repeated proximity queries (trilateration); fuzz or coarsen where appropriate.

## Interview follow-ups
**Q1: Design nearby drivers for a ride-hailing app.** Geo-sharded in-memory cell index, throttled location updates with TTL, expanding-ring candidate search, ETA ranking, availability filtering.
**Q2: Design nearby restaurants.** Static geo index (PostGIS/ES), candidate generation by radius, ranking by distance/rating/open-now, caching hot cells.
**Q3: How do you handle a dense downtown hot shard?** Smaller cells, shard by cell hash, cap candidates, cache static results; provision for peak density not average.
**Q4: Nearest driver vs best driver — what else matters?** ETA, driver rating, vehicle type, fairness/utilisation, surge pricing zones; distance is one input.

- Bounding-box map queries cluster results at low zoom; radius queries serve lists.

Capacity planning follows the write path for dynamic search: location updates per second, cell-map memory per shard, and query fan-out across rings determine node count, while static search scales on query volume and cache hit ratio. Both should be load-tested at peak density in the densest city, not at average density nationally.

## Cheat sheet
- Two stages: geo candidate generation, then exact filter + ranking.
- Static: PostGIS/ES + caching. Dynamic: in-memory cell maps, geo-sharded, TTL expiry.
- Expanding-ring search adapts to density; cap candidates downtown.
- Rank drivers by ETA, not straight-line distance.
- Throttle location updates; write only on movement/cell change.
- Fuzz precise locations where privacy requires.

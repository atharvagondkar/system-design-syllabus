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

## Deep dive — derivations, edge cases and decision rules

Expanding-ring search has a cost profile driven by density $\rho$ of available entities. To find $K$ candidates, the search must cover area about $K/\rho$, so the required radius scales as $\sqrt{K/(\pi\rho)}$: halving density does not double the radius, it multiplies it by $\sqrt{2}$, but the number of cells inspected grows in proportion to area and therefore doubles. This is why sparse-area queries are the expensive tail — each ring adds cells while yielding few candidates — and why a maximum radius or cell budget must terminate expansion even when $K$ is unmet. Ranking then applies a second filter: if ETA computation costs $c$ per candidate and $M$ candidates survive distance filtering, ranking cost is $Mc$, so capping $M$ by straight-line distance before ETA calls is what keeps the expensive stage bounded:

$$R_K \approx \sqrt{\frac{K}{\pi \rho}}, \qquad \text{cells inspected} \propto \frac{K}{\rho \cdot A_{\text{cell}}}, \qquad \text{ETA cost} = M \cdot c$$

Freshness adds a probabilistic term for dynamic entities: a driver whose last update is $\tau$ seconds old at speed $v$ may be up to $v\tau$ from the indexed position, so effective position uncertainty grows linearly with staleness, and at 40 km/h a 15-second-old position is uncertain by roughly 167 metres — enough to misrank drivers near the pickup point. TTL expiry should therefore be set from speed and ranking sensitivity, not from storage convenience.

**Second hypothetical example.** Imagine a courier marketplace in a city with 6,000 online couriers spread over 400 square kilometres, but with density varying from 90 per square kilometre downtown to 2 per square kilometre at the fringe. Downtown, finding 20 candidates needs area $20/90 \approx 0.22\ \text{km}^2$, a radius near 270 metres, covered by a single ring of resolution-9 cells. At the fringe, the same 20 candidates need $10\ \text{km}^2$, radius about 1.8 km, and roughly 95 resolution-9 cells inspected — most empty. If queries split evenly between zones, fringe queries dominate cell-lookup cost despite identical candidate counts. Sensitivity check: if courier supply halves at the fringe to 1 per square kilometre, required area doubles to $20\ \text{km}^2$ and cells inspected roughly double, while downtown barely notices; if instead $K$ doubles to 40 candidates for better matching, area doubles everywhere, so matching quality is bought with search area, and the bill lands disproportionately on sparse zones.

Edge cases extend past density. Availability is not binary: a driver finishing a trip in two minutes near the pickup may beat an idle driver eight minutes away, so candidate generation that filters strictly on current availability discards the best option. Surge or incentive zones create feedback where proximity results change driver behaviour, invalidating the density assumptions the search was tuned under. Repeated queries from slightly shifted points can triangulate a fuzzed location, so privacy jitter must be consistent per entity rather than resampled per query. Map-viewport queries at low zoom return clusters whose counts must stay stable while panning, or pins flicker between cluster and individual rendering. Finally, entities near shard boundaries need cross-shard ring expansion; a search that stops at a city shard edge manufactures artificial scarcity at exactly the places two service areas meet.

Decision rules: if density varies by orders of magnitude across the service area, then expand rings adaptively with a cell budget, because fixed radius either starves sparse zones or floods dense ones. If ETA calls are the expensive stage, then pre-filter by straight-line distance and cap $M$, because ranking cost is linear in survivors. If positions go stale faster than ranking tolerates, then shorten TTL and update intervals for entities near demand, because uncertainty grows as $v\tau$. If results must be stable while panning, then order deterministically and cluster by cell, because jitter in ordering reads as product brokenness.

### Sources
- [PostGIS ST_DWithin documentation](https://postgis.net/docs/ST_DWithin.html)
- [Elasticsearch geo queries documentation](https://www.elastic.co/guide/en/elasticsearch/reference/current/geo-queries.html)

## Cheat sheet
- Two stages: geo candidate generation, then exact filter + ranking.
- Static: PostGIS/ES + caching. Dynamic: in-memory cell maps, geo-sharded, TTL expiry.
- Expanding-ring search adapts to density; cap candidates downtown.
- Rank drivers by ETA, not straight-line distance.
- Throttle location updates; write only on movement/cell change.
- Fuzz precise locations where privacy requires.

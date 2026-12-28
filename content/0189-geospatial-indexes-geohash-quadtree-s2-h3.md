---
title: Geospatial indexes: geohash, quadtree, S2, H3
group: 9 · Real-time & geo
order: 189
---
# Geospatial indexes: geohash, quadtree, S2, H3

## Definition
A geospatial index maps two-dimensional locations (latitude/longitude) into a structure supporting proximity queries: find points within radius R, nearest neighbours, points in a bounding box. Geohash encodes coordinates as a base32 string with prefix = containment. Quadtree recursively subdivides space into quadrants. S2 (Google) projects the sphere onto a cube with Hilbert-curve cell IDs. H3 (Uber) uses a hexagonal hierarchical grid with 16 resolutions.

## Intuition
Databases index one dimension well; geography is two. Every geo index is a trick to linearise 2D space so nearby points usually share prefixes or cells, turning "within 2 km" into a handful of range/prefix lookups plus exact distance filtering. The imperfections — boundary effects, distortion near poles, cells of varying shape — are where design judgement lives.

## Diagram

```
[Point lat/lon] --> [Cell ID: geohash / S2 / H3 / quadtree]
                          |  centre cell + neighbour ring
                          v
                    [Candidates] --> [Exact haversine filter]
```

## How it works / Formal theory
Geohash interleaves longitude/latitude bits (Morton/Z-order) and base32-encodes: length 5 ≈ 4.9×4.9 km cells, length 6 ≈ 1.2×0.6 km, length 7 ≈ 153×153 m. Prefix queries find a cell, but neighbours across a boundary share no prefix, so radius search checks the cell plus 8 neighbours at a precision matched to R. Quadtree subdivides until cells hold few points, adapting to density — dense cities get deep trees, oceans stay shallow — at the cost of a custom structure to shard and rebalance. S2 cells are quadrilaterals on cube faces with Hilbert ordering, giving good locality and exact spherical geometry; cell IDs are 64-bit integers, range queries cover regions with cell unions. H3 hexagons have uniform neighbour distance (all 6 neighbours equidistant, unlike squares' diagonal problem) and consistent area per resolution; resolution 9 hexagons average ~0.105 km² (edge ~174 m), resolution 8 ~0.74 km². H3's hierarchy is approximate: children do not perfectly tile parents.

```
radius search pattern:
  choose cell size ~ R
  candidate cells = cell(point) + neighbours (ring)
  fetch points in candidate cells -> exact haversine filter -> sort by distance
haversine / great-circle distance for final filtering, never cell distance alone
```

Databases offer native options: PostGIS GiST indexes with `ST_DWithin`, Redis GEO (geohash-backed sorted set), Elasticsearch geo_point/geo_shape, MongoDB 2dsphere. For moving objects, cell membership updates on movement; update rate and cell size trade off (small cells = precise queries, constant cell changes).

## Worked example
Hypothetical: find restaurants within 2 km in a city with 200,000 venues. Geohash precision 6 cells are ~1.2×0.6 km; a 2 km radius needs the centre cell plus two rings (25 cells) to be safe, fetching maybe 3,000 candidates, then haversine-filtering to 400 within radius. With H3 resolution 8 (edge ~461 m), a k-ring of radius 4 covers ~2 km with 61 hexagons; candidate fetch similar. Query cost is dominated by candidate count, which density decides: the same query in a dense downtown returns 10× candidates of a suburb. Index storage: one 64-bit cell ID per venue per resolution stored; storing two resolutions (8 and 9) doubles index size but lets queries pick cell size by radius. Redis GEOSEARCH handles this pattern in memory for moderate datasets; PostGIS handles it with full SQL and polygon support.

## Comparisons & trade-offs

| Index | Cell shape | Hierarchy | Strengths | Weaknesses |
|---|---|---|---|---|
| Geohash | Rectangles, latitude-distorted | Prefix = parent | Simple, string prefix in any DB | Boundary neighbours, pole distortion |
| Quadtree | Squares, adaptive depth | Tree | Density-adaptive | Custom sharding/rebalancing |
| S2 | Cube-face quadrilaterals | Exact, 30 levels | Spherical accuracy, range coverings | Complexity, library dependence |
| H3 | Hexagons | Approximate parent/child | Uniform neighbours/area, analytics | Not exact tiling, pentagon cells |
| PostGIS GiST | R-tree over geometries | Tree | Full geometry, SQL | Heavier than cell IDs |

## Failure modes & traps
- Searching only the centre cell and missing points across the boundary.
- Cell precision mismatched to radius: huge cells fetch a city; tiny cells need enormous rings.
- Using Euclidean distance on raw lat/lon degrees; longitude degrees shrink toward poles.
- Forgetting exact distance filtering after candidate fetch; cells are approximations.
- Moving objects updating cell membership every GPS tick, overwhelming writes; update on cell change only.
- Antimeridian/pole edge cases breaking bounding boxes.

## Interview follow-ups
**Q1: Geohash vs H3 for a delivery platform?** H3 hexagons give uniform neighbour distance and clean aggregation analytics; geohash is simpler with plain string prefixes in existing databases. Both need neighbour-ring search plus exact filtering.
**Q2: How do you query "within 500 m" efficiently?** Pick cell size near 500 m, fetch centre + neighbour ring, haversine-filter, sort. Candidate count scales with density.
**Q3: Why not index lat and lon separately?** Range intersection of two 1D indexes still scans many points outside the radius and performs poorly for nearest-neighbour; space-filling curves preserve 2D locality in 1D.
**Q4: Moving drivers updating location every 4 seconds — index choice?** Cell-ID index (H3/geohash) in Redis/sharded store, update only on cell change or throttled, query by ring of cells.

## Deep dive — derivations, edge cases and decision rules

Candidate generation cost is set by geometry: a radius-$R$ query must inspect every cell intersecting the disc, so inspected area is at least $\pi R^2$ and grows by a boundary term proportional to cell size. For square cells of side $s$, the inspected region approximates a square of side $2R + s$ when using a fixed neighbour ring, giving an over-fetch ratio near $(2R+s)^2 / (\pi R^2)$; with $s = R$ that ratio is about $9/\pi \approx 2.9$, meaning nearly two-thirds of fetched candidates are discarded by exact filtering, while $s = R/2$ lowers the ratio toward $6.25/\pi \approx 2.0$ at the cost of touching more cells. Hexagonal rings soften the boundary term because ring $k$ contains $1 + 3k(k+1)$ cells approximating a disc more closely than a square ring, which is the concrete sense in which hexagons waste less fetch:

$$\text{cells}_{\text{hex}}(k) = 1 + 3k(k+1), \qquad \text{over-fetch} \approx \frac{(2R+s)^2}{\pi R^2}$$

Latitude distortion enters geohash and any degree-based grid: a cell spanning $\Delta\lambda$ degrees of longitude has physical width proportional to $\cos\varphi$ at latitude $\varphi$, so a cell that is square at the equator is half as wide at $60^\circ$, and neighbour rings sized for the equator under-cover east–west at high latitudes unless precision or ring radius adapts. S2 and H3 avoid most of this by construction on the sphere, which is why their cell areas vary modestly rather than collapsing toward the poles.

**Second hypothetical example.** Suppose a pharmacy finder stores 1.2 million locations and serves radius queries of 3 km in cities averaging 800 locations per square kilometre downtown. The disc area is about $28.3\ \text{km}^2$, so roughly 22,600 true results exist downtown — already too many to return, meaning ranking and limiting dominate after candidate generation. With H3 resolution 8 cells averaging $0.74\ \text{km}^2$, a ring of radius 4 gives 61 cells covering about $45\ \text{km}^2$, fetching perhaps 36,000 candidates to keep 22,600, an over-fetch near 1.6. Sensitivity check: if query radius doubles to 6 km, disc area and candidate count roughly quadruple to about 144,000 fetched, so latency grows with area, not radius; if instead cell resolution halves in area by moving to resolution 9, cells touched roughly double while over-fetch falls only modestly, so finer cells help most when density is low and per-cell overhead is cheap, and hurt when each cell lookup is a network round trip.

Edge cases include the poles and antimeridian, where longitude wraps and naive bounding boxes span the whole map; cell systems handle this internally, hand-rolled degree arithmetic usually does not. Points exactly on cell boundaries flip membership under tiny GPS jitter, so moving-object indexes need hysteresis or they churn writes. Polygon queries — delivery zones, service areas — are not radius queries with extra steps; covering a polygon with cells requires choosing resolution by boundary complexity, and a coarse covering leaks outside the zone. Privacy-sensitive indexes face a subtler issue: storing a fine-grained cell ID is storing location, and truncating precision for privacy must happen before persistence, not at display time. Finally, two resolutions stored per point can disagree after updates if only one is refreshed, producing queries that find a point at one radius and miss it at another.

Decision rules: if queries span many radii, then store multiple resolutions or use a covering algorithm, because one cell size cannot be near-optimal for both 200 m and 20 km. If the workload is analytics aggregation over areas, then choose H3, because uniform hexagons make counts comparable across cells. If exact spherical geometry and region coverings matter, then choose S2, because its hierarchy tiles exactly. If the team needs something working inside an existing relational database today, then use PostGIS or geohash prefixes, because operational simplicity beats geometric elegance at moderate scale.

### Sources
- [H3 geospatial indexing system overview](https://h3geo.org/docs/core-library/overview/)
- [Redis geospatial indexes documentation](https://redis.io/docs/latest/develop/data-types/geospatial/)

## Cheat sheet
- Geo index = linearise 2D so proximity becomes prefix/range lookups.
- Always: candidate cells (centre + neighbours) → exact haversine filter.
- Geohash-6 ≈ 1.2×0.6 km; H3 res 9 ≈ 0.105 km², res 8 ≈ 0.74 km².
- Hexagons: uniform neighbour distance; squares have diagonal distortion.
- Match cell size to query radius; density decides candidate count.
- PostGIS/Redis GEO/Elasticsearch provide native implementations.

---
title: Spatial sharding and hot-region handling
group: 9 · Real-time & geo
order: 195
---
# Spatial sharding and hot-region handling

## Definition

Spatial sharding partitions location data by geography — geohash prefix, S2/H3 cell, city, or region — so each shard owns the entities in its area and proximity queries touch few shards. Hot-region handling addresses the skew that geography guarantees: downtown cores, airports, and event venues concentrate entities and queries into a tiny area, so a naive equal-area partition creates shards with orders of magnitude more load than rural ones. The design problem is balancing locality, which wants stable geographic boundaries, against load balance, which wants boundaries that move with density.

## Intuition

Cutting a map into equal squares feels fair until you notice one square contains a capital city's downtown and another contains farmland. Geography is a power-law workload: people, drivers, and restaurants cluster. Good spatial sharding therefore partitions by density, not area — small cells where it is busy, huge cells where it is empty — and accepts that the partition map itself becomes data that must be versioned, cached, and occasionally redrawn.

## Diagram

```
[Entities] --> [Spatial shards: cells sized by density]
                    downtown: split fine   rural: coarse
[Query] --> [Intersecting cells] --> [Merge + exact filter]
```

## How it works / Formal theory

Common schemes: fixed geohash/H3 prefix sharding (simple, but hot prefixes); adaptive quadtrees that split cells when entity count or QPS crosses a threshold and merge when quiet; city/region sharding for products that naturally operate per metro; and consistent hashing over cell IDs to spread cells across nodes while keeping each cell's data together. Queries spanning cell borders fan out to neighbouring cells, so cell size trades fan-out against per-shard load: cells much smaller than the query radius mean many shards per query, cells much larger mean scanning many irrelevant entities.

```
load(cell) ≈ entities(cell) × update_rate + queries(cell) × scan_cost
split when load(cell) > threshold; merge below threshold/4 (hysteresis)
query fan-out ≈ cells intersecting circle(radius r)
```

Hot-region mitigations layer on top: split hot cells finer (higher H3 resolution downtown), replicate read-heavy hot cells to multiple nodes with load-balanced reads, cache popular radius results briefly, and shed or degrade precision under spikes. Writes are harder to replicate away than reads, so write-hot cells (a stadium emptying, a festival) may need sub-cell partitioning by entity ID within the cell, sacrificing pure locality for write spread and paying fan-out on reads.

Rebalancing moves cells between nodes as density shifts by time of day — business districts peak at lunch, residential areas at night. Movement must be online: copy cell data, dual-write or replay updates, flip routing via a versioned partition map, then drop the old copy. Clients and gateways cache the map with a version and refresh on mismatch errors.

## Worked example

Hypothetical: a driver-location service shards by H3 resolution-7 cells (~5 km²). A rural cell holds 3 drivers; a downtown cell at Friday 19:00 holds 4,000 drivers updating every 5 seconds — 800 writes/second plus most of the city's dispatch queries, while the median cell sees near-zero load. Splitting downtown to resolution 9 (~0.1 km²) spreads those drivers across ~50 cells, but a 3 km radius query now intersects hundreds of small cells. The practical compromise: resolution 8 downtown with read replicas for the hottest cells, and query planning that fetches candidate cells then filters by exact distance. Load per shard, not area per shard, is the number that must be roughly equal.

## Comparisons & trade-offs

| Option | Strengths | Costs / when it loses |
|---|---|---|
| Fixed geohash/H3 prefix | Simple routing, stable boundaries, easy reasoning | Downtown shards melt while rural shards idle |
| Adaptive quadtree splitting | Cells sized by density; balances load automatically | Partition map churn; split/merge logic and routing complexity |
| City/region shards | Matches operations, pricing, and data-residency boundaries | Largest metro still hot internally; cross-city queries awkward |
| Hash of cell ID over nodes | Even node utilisation, easy node addition | Neighbouring cells scatter; radius queries fan out widely |

## Failure modes & traps

- Equal-area partitioning that ignores density, guaranteeing hot shards exactly where the business is most valuable.
- Cells far smaller than typical query radius, so every proximity search fans out to hundreds of shards and tail latency is set by the slowest.
- Boundary effects: entities near a cell edge are invisible to queries that forget neighbouring cells, producing 'no drivers nearby' next to a busy street.
- Rebalancing by moving cells without a versioned routing map, so gateways send writes to old owners and data forks silently.
- Splitting a hot cell during the spike that made it hot, adding migration load to an already saturated shard; pre-split known hotspots before events.
- Optimising only for reads with replicas while write load on the hot cell's primary remains the actual bottleneck.

## Interview follow-ups

**Q1. How do you choose cell size?** Balance query fan-out against per-shard load: cells near the typical query radius minimise fan-out, but density may force smaller cells downtown with replicas to absorb reads.

**Q2. What makes a region hot and what do you do first?** Entity and query density; first split finer or replicate reads, cache hot radius results, and only then consider sub-cell ID partitioning if writes dominate.

**Q3. How does rebalancing work without downtime?** Copy the cell, replay concurrent updates, flip a versioned partition map, verify, then delete the source; routers refresh the map on version mismatch.

**Q4. Why not hash drivers randomly across shards?** Writes balance perfectly but every radius query must ask every shard; spatial locality is the entire point of the index.

## Deep dive — derivations, edge cases and decision rules

Spatial shard load can be modelled cell by cell as writes plus reads: entities in the cell times their update rate, plus queries touching the cell times scan cost. The failure of equal-area partitioning is visible in the variance of that sum, not its mean. If entity density follows a steep gradient toward a centre, the hottest cell may hold hundreds of times the median load, and fleet capacity is set by that maximum. Splitting a cell into $s$ subcells divides write load roughly by $s$ if entities spread evenly inside it, but a radius query of radius $r$ over cells of width $w$ touches on the order of $(2r/w+1)^2$ cells, so fan-out grows quadratically as cells shrink. Tail latency then follows the slowest of many shard responses: with fan-out $f$ and per-shard p99 latency $L$, the probability at least one response exceeds $L$ is $1-0.99^f$, which is about 63% at $f=100$. This is why finer splitting eventually makes queries slower even as each shard gets less loaded.

$$
load_i = E_i u + Q_i s_i, \qquad
fanout \approx \left(\frac{2r}{w}+1\right)^2, \qquad
P(\text{any shard} > p99) = 1 - 0.99^{f}
$$

Read replicas change only the $Q_i s_i$ term; write-hot cells need finer splits or secondary partitioning by entity ID, which converts a locality problem into a scatter-gather problem. Caching radius results helps when many queries share a centre, such as a stadium or airport, but cache keys must quantise location, and quantisation reintroduces boundary errors that exact filtering must clean up.

**Second hypothetical example.** Hypothetical: a ride-hailing cell of width 2 km downtown holds 6,000 drivers updating every 4 seconds, i.e. 1,500 writes/s, and serves 300 radius queries/s of radius 1.5 km. Splitting into four 1 km cells cuts writes to about 375/s each if drivers spread evenly, while fan-out rises from roughly $(3/2+1)^2 \approx 6$ cells to $(3/1+1)^2 = 16$ cells per query. Sensitivity: if update interval halves to 2 seconds, write load doubles to 3,000/s in the unsplit cell and splitting becomes urgent, whereas query cost is unchanged. If instead query radius doubles to 3 km, fan-out at 1 km cells becomes about 49 cells, and the p99 argument above says most queries will wait on a slow shard; at that point coarser cells plus in-shard spatial indexing, or precomputed neighbour aggregates, beat further splitting. The optimum cell width therefore tracks query radius and update rate jointly, not density alone.

Additional edge cases: entities exactly on cell boundaries flipping ownership as GPS jitter crosses the line, causing write churn between shards unless ownership uses hysteresis or last-cell stickiness; queries near poles or the antimeridian, where cell adjacency is not a simple grid; time-of-day migration, where the hot cell at 09:00 is an office district and at 23:00 an entertainment district, so static splits waste capacity half the day; and special events creating a hot cell for ninety minutes, faster than rebalancing can safely move data. Cross-border regions add data-residency constraints that forbid the obvious neighbouring shard. Finally, deleting entities is easy to forget in replicas and caches, so a driver who logged off keeps appearing in one replica's results.

Decision rules: if write load dominates a hot cell, then split finer or sub-partition by entity ID because replicas cannot absorb writes. If read load dominates and queries repeat, then replicate or cache because fan-out stays constant while capacity multiplies. If typical query radius is much larger than cell width, then coarsen cells or add a coarse aggregate index, because fan-out tail latency dominates. If density varies strongly by time of day, then use scheduled pre-splits for known peaks rather than reactive splitting during the spike, because migration adds load exactly when headroom is gone. If boundary churn is measurable, then add ownership hysteresis, because correctness of counts matters more than perfect locality.

### Sources

- [H3 geospatial indexing system](https://h3geo.org/)
- [S2 geometry library](https://s2geometry.io/)

## Cheat sheet

- Partition by density, not area: small cells downtown, huge cells rural.
- load(cell) = entities × update rate + queries × scan cost; split/merge with hysteresis.
- Cell size vs query radius sets fan-out; always include neighbour cells.
- Read replicas fix read-hot cells; write-hot cells need finer splits or ID sub-partitioning.
- Versioned partition map + copy-replay-flip for online rebalancing.

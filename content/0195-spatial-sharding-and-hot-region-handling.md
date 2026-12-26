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

## Cheat sheet

- Partition by density, not area: small cells downtown, huge cells rural.
- load(cell) = entities × update rate + queries × scan cost; split/merge with hysteresis.
- Cell size vs query radius sets fan-out; always include neighbour cells.
- Read replicas fix read-hot cells; write-hot cells need finer splits or ID sub-partitioning.
- Versioned partition map + copy-replay-flip for online rebalancing.

---
title: Maps tiles: raster/vector tiles, tile CDN caching
group: 9 · Real-time & geo
order: 192
---
# Maps tiles: raster/vector tiles, tile CDN caching

## Definition

Map tiles are the pre-rendered or vector-encoded square chunks into which a web map is divided at each zoom level, addressed by zoom/x/y coordinates and fetched as the user pans and zooms. Raster tiles are finished images (PNG/JPEG/WebP); vector tiles (commonly Mapbox Vector Tile format over Protocol Buffers) carry geometry and attributes that the client styles and renders. Because tile URLs are deterministic and content changes slowly, tiles are among the most cacheable objects on the internet, and a CDN in front of tile storage is the standard serving architecture.

## Intuition

A map is too large to send whole and too detailed to render per request, so it is cut like a mosaic: the client asks only for the squares currently on screen, at the detail level matching the zoom. Each zoom level quadruples the tile count, which is why the pyramid, not the single map, is the unit of design. Caching works because thousands of users looking at the same city request byte-identical squares; the origin should almost never hear about a popular tile twice.

## Diagram

```
[Map client] --> [CDN: tile cache z/x/y] --miss--> [Tile origin/render]
                       hit: byte-identical tiles for all viewers
```

## How it works / Formal theory

In the slippy-map scheme, zoom 0 is one 256×256 tile for the world; each increment doubles tiles per axis, so zoom z has 2^z × 2^z tiles. Web Mercator projection makes tiles square and latitude is clipped near ±85.05°. A viewport of 1920×1080 needs roughly 8×5 = 40 tiles at 256 px, fewer with 512 px retina tiles. Tile coordinates derive from longitude/latitude by the standard Mercator formulas, and clients prefetch neighbours around the viewport edge.

```
tiles_at_zoom(z) = 4^z          z=10 → ~1M, z=15 → ~1B, z=18 → ~68B
tile_x = floor((lon + 180) / 360 × 2^z)
storage ≈ Σ over zooms of (populated_tiles × avg_tile_bytes)
```

Nobody pre-renders zoom 18 for the whole planet; populated land tiles are a small fraction, and strategies mix pre-rendering hot zooms/regions, rendering on demand with cache fill, and generating vector tiles from a spatial database or planet-scale extract. Vector tiles shift work to the client GPU: one tile set serves many styles, labels rotate and localise client-side, and payloads are often 20–100 KB compressed versus similar raster sizes, but weak devices pay rendering cost and styling logic ships to every client.

CDN caching uses long TTLs with versioned URLs or style/data version in the path, because invalidating billions of tile URLs is impractical; a new data release rolls out by changing the version segment. Cache keys must exclude irrelevant query parameters, and hit ratio is the governing metric — popular city tiles at mid zooms should hit above 95%. Origin shielding collapses cache misses from many edge locations into one origin fetch. Overzooming (scaling a parent tile beyond its native zoom) covers sparse high-zoom demand without generating empty tiles.

## Worked example

Hypothetical: a delivery app serves 5 million map sessions/day, each fetching 60 tiles across pans and zooms, for 300 million tile requests/day, averaging ~3,500/second and peaking near 12,000/second. At 30 KB average per vector tile, egress is 9 TB/day from the CDN, but with a 96% hit ratio the origin sees only ~140 requests/second of misses. Pre-rendering zooms 0–14 for populated areas might mean tens of millions of tiles; at 30 KB that is roughly a terabyte, cheap in object storage. The expensive mistake would be rendering tiles per request on origin servers: 12,000 renders/second of spatial queries, when caching reduces origin work by a factor of twenty-five.

## Comparisons & trade-offs

| Option | Strengths | Costs / when it loses |
|---|---|---|
| Raster tiles | Renders anywhere, predictable look, simple clients | Style or language change means re-rendering everything; larger at retina sizes |
| Vector tiles | One dataset, many styles/locales; smooth zoom and rotation | Client CPU/GPU cost; styling complexity; label placement on device |
| Pre-render everything | Origin is pure object storage; latency is CDN latency | Storage and regeneration cost explode at high zooms; stale between releases |
| Render on demand + cache | Only requested tiles exist; fresher data | First viewer pays render latency; origin must survive miss storms |

## Failure modes & traps

- Cache-busting query parameters from the client library silently destroying CDN hit ratio, turning a storage problem into a rendering-capacity crisis.
- Pre-rendering high zooms globally, including oceans and empty land, instead of populated-tile lists or on-demand generation with overzoom.
- Forgetting that a data update invalidates tiles at every zoom containing the changed feature, including parent tiles whose simplified geometry also shows it.
- Serving one style/language raster set to a global audience, then multiplying storage and render pipelines per locale instead of moving to vector tiles.
- Tile seams: labels and line casings clipped at tile edges when rendering lacks a buffer margin around each tile's extent.
- Letting tile URLs be enumerable and unauthenticated without rate limits, inviting scrapers to harvest the whole pyramid at your CDN egress cost.

## Interview follow-ups

**Q1. Why are tiles so cacheable?** URLs are deterministic functions of zoom/x/y and content changes on release cadence, not per user, so identical bytes serve everyone viewing the same area.

**Q2. Raster or vector for a new product?** Vector if you need multiple styles, locales, rotation, or smooth zoom and clients are capable; raster for maximum compatibility, print-like fidelity, or very weak devices.

**Q3. How do you roll out updated map data?** Version the tile path or style version and let old tiles age out of caches, rather than purging billions of URLs; pre-warm hot regions if the release is major.

**Q4. How much storage does the pyramid need?** Sum populated tiles per zoom times average bytes; mid zooms dominate count, high zooms dominate if pre-rendered, which is why high zooms are usually on-demand or overzoomed.

## Deep dive — derivations, edge cases and decision rules

Tile economics follow from the pyramid's growth rate and the cache's hit ratio acting together. Zoom $z$ contains $4^z$ tiles, so each additional zoom quadruples the addressable set, but requests concentrate on populated places and mid zooms, meaning the working set is far smaller than the pyramid. If requests arrive at rate $\lambda$ with hit ratio $h$, origin load is $\lambda(1-h)$, and the sensitivity is brutal near high hit ratios: improving $h$ from 0.95 to 0.96 cuts origin load by a fifth, while dropping from 0.95 to 0.90 doubles it. Storage obeys the populated-tile sum: if fraction $f_z$ of zoom-$z$ tiles are populated and average tile size is $b_z$, storage is $\sum_z f_z 4^z b_z$, dominated by the deepest pre-rendered zoom because $4^z$ outgrows any plausible decline in $f_z$:

$$\text{origin load} = \lambda (1-h), \qquad \text{storage} = \sum_z f_z \, 4^z \, b_z, \qquad \text{tiles}(z) = 4^z$$

Viewport geometry sets per-session demand: a $W \times H$ viewport with tile size $t$ pixels needs about $(W/t + 1)(H/t + 1)$ tiles including partial edge tiles, so moving from 256 to 512 pixel tiles roughly quarters tile count while each tile carries about four times the pixels — request count falls, bytes stay similar, and cache granularity coarsens, which can lower hit ratio for panning users who re-fetch large tiles for small movements.

**Second hypothetical example.** Consider a property-search map with 1.8 million sessions per day, each fetching 45 tiles, for 81 million tile requests daily, averaging about 940 per second and peaking near 3,400 per second. At a 94% hit ratio, origin sees roughly 200 requests per second at peak; at 30 KB per vector tile, CDN egress is about 2.4 TB per day. Pre-rendering zooms 0–15 for populated areas at, say, 60 million tiles averaging 25 KB needs about 1.5 TB of object storage. Sensitivity check: if hit ratio halves its miss rate improvement in reverse — falling from 94% to 88% because a client release adds a cache-busting parameter — origin peak load doubles to about 400 requests per second with no change in user traffic, which is why hit ratio is monitored as a capacity metric; if instead sessions double to 3.6 million daily, request rate doubles but origin load grows less than proportionally if the same cities dominate, because the working set saturates and hit ratio rises with popularity.

Edge cases include label and geometry seams where features crossing tile boundaries are clipped without buffer, producing cut-off road casings and missing labels that only appear at specific zooms. Overzooming a parent tile magnifies raster pixels or vector geometry beyond its designed detail, so roads look thick and labels sparse — acceptable for sparse regions, jarring if applied to a city by a misconfigured maximum zoom. Style changes invalidate raster tiles globally while vector tiles survive, but a vector style referencing a renamed layer breaks rendering just as completely, with errors visible only client-side. Tile coordinates at the antimeridian wrap in $x$ but not $y$, and clients that request out-of-range $y$ near the poles generate origin 404s that pollute cache metrics. Finally, personalised overlays — a user's saved places — must never be baked into shared tiles, or one user's data leaks into another's cached map.

Decision rules: if origin load spikes without traffic growth, then audit cache keys and hit ratio first, because $\lambda(1-h)$ doubles on small hit-ratio losses. If multiple styles or locales are required, then choose vector tiles, because raster multiplies storage and render pipelines per variant. If high zooms are requested rarely and sparsely, then render on demand with overzoom fallback, because pre-rendering $4^z$ tiles for empty land buys storage nobody reads. If map data updates frequently in small areas, then version tile paths by release, because purging individual tiles across all zooms containing a changed feature is error-prone and slow.

### Sources
- [OpenStreetMap Wiki: Slippy map tilenames](https://wiki.openstreetmap.org/wiki/Slippy_map_tilenames)
- [Mapbox Vector Tile specification](https://raw.githubusercontent.com/mapbox/vector-tile-spec/master/2.1/README.md)

## Cheat sheet

- Zoom z has 4^z tiles; each level quadruples count. Web Mercator, 256 or 512 px tiles.
- Viewport ≈ 40 tiles at 256 px; sessions fetch tens of tiles with panning/prefetch.
- CDN hit ratio >95% for hot tiles is the metric that sizes the origin.
- Version tile URLs for releases; do not purge the pyramid.
- Vector tiles: client renders, many styles/locales from one dataset. Raster: server renders, universal compatibility.

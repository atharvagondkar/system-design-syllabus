---
title: Cell-based architecture in depth
group: 13 · Architecture patterns
order: 264
---
# Cell-based architecture in depth

## Definition
Cell-based architecture partitions a system into multiple independent cells, each a complete stack slice (compute, data, queues) serving a subset of tenants/users/requests, with a thin routing layer directing each request to its cell. A failure, bad deploy, or poison tenant inside one cell affects only that cell's share of traffic — blast radius is bounded by design rather than by hope. Cells generalise sharding from data to the whole system, and are the pattern behind large-scale systems at AWS (cellular architecture), Slack, and others needing predictable failure isolation at scale.

## Intuition
In a single global fleet, every deploy, config push, and pathological tenant is a global event. Cells convert global events into local ones: deploy to one cell, watch, proceed cell by cell; a cell failure degrades 1/N of users while the rest never notice. The price is duplicated capacity, a routing/placement layer, and the discipline that cells share as little as possible — shared dependencies reintroduce global blast radius through the back door.

## Diagram

```
[Tenant] --> [Cell router] --> [Cell: app + DB + queue] x N
   deploy/fail one cell = 1/N blast radius; no shared request-path deps
```

## How it works / Formal theory
**Design elements.** (1) Routing layer: stateless, highly available, maps tenant/user/request key → cell via placement directory; must be simpler and more reliable than cells themselves (anycast/DNS/global LB plus lookup service). (2) Cell independence: own database/shards, queues, caches, config, deploy pipeline stages; shared services (identity, billing) are either replicated per cell or treated as global dependencies with explicit failure analysis. (3) Placement: tenants assigned to cells balancing load/size; migration tooling moves tenants between cells (rebalancing, evacuating a cell, graduating large tenants to dedicated cells). (4) Cell size: small enough to bound blast radius, large enough for efficiency — hypothetical: 20 cells → one cell failure affects 5% of tenants; deploy risk per step likewise. Capacity: cells absorb their own peaks; N+1 thinking per cell or spare cell capacity for evacuation.

**Operations.** Deploys roll cell by cell with bake time and automatic halt — a bad release burns one cell's error budget, not the fleet's. Incident response gains a lever: evacuate/shed a cell, shift its tenants. Observability per cell with fleet rollups; alerting distinguishes one-cell (local) from all-cell (global dependency) failures. Data: cross-cell queries/analytics via aggregation pipelines, not live joins; global features (search across tenants) designed as fan-out with partial results or central indexes fed by events.

**Costs and limits.** Duplicated baseline capacity and per-cell overhead (minimum viable stack × N), placement/migration engineering, and feature consistency during staggered rollouts. Cells do not fix global dependencies (identity provider, DNS, a shared control plane) — those need their own isolation or acceptance as global risks. Start cells when blast-radius incidents or deploy fear justify them; premature cellularisation taxes a small system.

## Worked example
Hypothetical: a collaboration SaaS with 40,000 tenants suffers two global incidents in a quarter: a bad config push and one tenant's import job saturating shared queues. Redesign into 10 cells, ~4,000 tenants each, placement by tenant ID hash with directory overrides for large tenants (top 5 get dedicated cells). Deploys roll one cell per 30 minutes with error-budget gates. Six months later: a bad deploy is halted after cell 1 (10% of tenants, 18 minutes) instead of global rollback; a poison tenant saturates its cell's queues while other cells' p99 is unchanged; one AZ event evacuates a cell's tenants to spare capacity in two neighbouring cells within the hour. Cost: ~15% infrastructure overhead from duplicated baselines and spare capacity, bought back in incident reduction and deploy confidence. Numbers illustrative; bounded blast radius is the measurable return.

## Comparisons & trade-offs
| Dimension | Single global fleet | Cell-based |
|---|---|---|
| Bad deploy blast radius | 100% of users | 1/N per rollout step |
| Poison tenant impact | Global queues/DB | Contained to its cell |
| Capacity efficiency | Highest (shared peaks) | Duplicated baselines, spare capacity |
| Operations | One pipeline, global pushes | Per-cell rollout, placement tooling |
| Cross-tenant features | Easy live queries | Aggregation/fan-out design |
| Global dependencies | Implicit everywhere | Must be explicitly minimised |

## Failure modes & traps
- **Shared database/control plane across cells**, reintroducing global blast radius while paying cell overhead.
- **Routing layer as SPOF** or as complex as the cells it routes to.
- **No tenant migration tooling**, so cells unbalance and evacuation is impossible.
- **Cells too large** (2 cells = 50% blast radius) or too small (overhead dominates).
- **Global config pushes** bypassing per-cell rollout discipline.
- **Cross-cell live joins** in the request path coupling cells back together.

## Interview follow-ups
**Q: Cells versus sharding?** A: Sharding partitions data; cells partition the entire stack — compute, data, queues, config, deploys — per tenant subset. Cells bound failure and change blast radius, not just data scale.

**Q: How many cells?** A: Enough that one cell's failure/deploy is tolerable (often 5–10% of traffic) without overhead dominating. Size by blast-radius target, tenant distribution, and minimum viable stack cost.

**Q: What must never be shared between cells?** A: Databases, queues, and config pushes in the request path. Truly global services (identity) need replication or explicit acceptance as global dependencies with their own resilience design.

**Q: How do deploys work with cells?** A: Cell-by-cell rollout with bake time and error-budget gates, automatic halt on regression. A bad release is contained to early cells and rolled back there.

**Q: Tenant migration between cells?** A: Placement directory plus data migration tooling (dual-write/CDC, verification, cutover) — required for rebalancing, evacuation, and graduating large tenants to dedicated cells.

## Cheat sheet
- Independent stack slices per tenant subset; thin routing layer maps tenant → cell.
- Blast radius = 1/N for failures, deploys, poison tenants; roll deploys cell by cell with gates.
- Share nothing in the request path; global dependencies explicit and separately hardened.
- Placement + migration tooling mandatory; spare capacity for cell evacuation.
- Pay duplicated-baseline overhead (~10–20%) for bounded failure — when incidents justify it.

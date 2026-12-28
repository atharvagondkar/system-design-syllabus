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

## Deep dive — derivations, edge cases and decision rules

**Blast radius, overhead, and evacuation capacity.** With $N$ equal cells, a cell-local failure affects fraction $1/N$ of tenants, but overhead moves the other way: each cell carries fixed baseline cost $F$ (minimum stack, spare capacity, per-cell data services), so total cost is roughly $NF$ plus variable cost, and efficiency falls as $N$ rises. The optimum balances expected incident cost against overhead: if cell-local incidents occur at rate $q$ per cell-year with cost proportional to affected tenants, expected annual incident cost falls as $1/N$ while overhead grows as $N$, giving an interior optimum rather than a maximal cell count. Evacuation adds a capacity constraint: to absorb one failed cell's load, remaining cells need aggregate spare capacity of at least one cell's peak, so each cell should run at utilisation at most $(N-1)/N$ of its provisioned capacity if load can be rebalanced evenly.

$$\text{blast radius}=\frac{1}{N} \qquad C_{\text{total}}\approx NF + C_{\text{variable}} \qquad u_{\max}=\frac{N-1}{N}$$

Tenant size skew breaks the equal-cell assumption: a cell containing several giant tenants has blast radius measured in revenue, not tenant count, so placement must balance load and value, and giant tenants may need dedicated cells. Deploy risk follows the same fraction: rolling one cell at a time caps exposure at $1/N$ per step, but total rollout time grows with $N$ times bake time, delaying security fixes.

**Second example (hypothetical).** A CRM platform with 60,000 tenants chooses 12 cells of 5,000 tenants each, capping a cell failure at about 8.3% of tenants. Each cell's fixed baseline is a hypothetical 9,000 dollars per month, so baselines total 108,000 dollars monthly against 9,000 for a single fleet, before variable costs. Cells run at 75% peak utilisation, below the $(12-1)/12\approx91.7\%$ evacuation ceiling, leaving room to absorb a neighbour. Sensitivity check: if cell count doubles to 24, blast radius halves to about 4.2% but baseline cost doubles to 216,000 dollars and rollout with 30-minute bakes stretches from 6 to 12 hours; if cell count halves to 6, baselines halve but one failure hits 16.7% of tenants and utilisation ceiling falls to 83%. If one tenant grows to 15% of revenue inside a cell, tenant-count blast radius understates business impact and that tenant should move to a dedicated cell.

**Edge cases beyond the usual list.** The cell router's placement data becomes a global dependency whose corruption misroutes every tenant. Cross-cell analytics pipelines can leak one cell's data into another's reports if tenant filters are dropped in aggregation. Global rate limiting or fraud signals computed per cell miss attacks distributed across cells. A shared identity provider outage still takes down all cells, so cell independence must be audited dependency by dependency. Cell-local backups restored into the wrong cell create cross-tenant exposure. Feature flags evaluated globally can still push a bad configuration to every cell simultaneously, bypassing deploy discipline. Tenant migration between cells during peak can saturate network links shared by other cells. Support tooling that assumes one database makes incident investigation across cells slow exactly when speed matters.

**Decision rules.** If expected incident cost saved by another cell is below its baseline cost $F$, then stop adding cells because overhead has overtaken blast-radius benefit. If a tenant dominates cell load or revenue, then give it a dedicated cell because skew invalidates equal-cell arithmetic. If cells share a request-path dependency, then either replicate it per cell or record it as a global risk because shared fate negates cell isolation. If rollout time with per-cell bakes delays urgent fixes unacceptably, then parallelise early cells cautiously because $N$ times bake time is a real cost. If evacuation has never been practised, then assume spare capacity is fictional because placement and data movement are the hard parts. If global config can change all cells at once, then route config through per-cell rollout because change blast radius matters as much as failure blast radius.

### Sources
- [AWS Builder Center: Cell-Based Architecture and Shuffle Sharding](https://builder.aws.com/content/3KAtNplsVR29VPXsUs6oK2BSpVe/shrinking-the-blast-radius-cell-based-architecture-and-shuffle-sharding-on-aws)
- [Google SRE Book: Addressing Cascading Failures](https://sre.google/sre-book/addressing-cascading-failures/)

## Cheat sheet
- Independent stack slices per tenant subset; thin routing layer maps tenant → cell.
- Blast radius = 1/N for failures, deploys, poison tenants; roll deploys cell by cell with gates.
- Share nothing in the request path; global dependencies explicit and separately hardened.
- Placement + migration tooling mandatory; spare capacity for cell evacuation.
- Pay duplicated-baseline overhead (~10–20%) for bounded failure — when incidents justify it.

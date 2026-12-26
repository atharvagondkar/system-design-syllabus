---
title: Cell architecture and blast-radius isolation
group: 10 · Reliability & SRE
order: 210
---
# Cell architecture and blast-radius isolation

## Definition

Cell architecture partitions a system into independent cells — self-contained stacks of compute, storage, and queues, each serving a subset of users or tenants — so a failure, bad deploy, or overload inside one cell affects only that subset. A thin routing layer directs each request to its cell. Cells bound blast radius by construction rather than by hope: instead of one global system that must never fail, there are many small systems whose individual failures are routine, survivable events. The pattern underpins large-scale services at cloud providers and is increasingly adopted wherever tenant isolation matters.

## Intuition

A ship's hull is divided into watertight compartments so one breach floods a section, not the vessel. Cells apply the same idea to software: the question shifts from 'how do we prevent failure?' to 'how many users can one failure possibly hurt?' If the answer is capped at, say, 2% of users by architecture, then deploys, experiments, and even AZ losses become proportionally safer, and on-call urgency scales with cell size instead of company size.

## Diagram

```
[Tenant] --> [Router: tenant -> cell] --> [Cell 1: full stack]
                                      --> [Cell 2: full stack]
                                      --> [Cell N]  blast radius = 1/N
```

## How it works / Formal theory

Each cell is a full stack slice: application instances, its own database or shard set, caches, queues, and configuration, sized for a fixed user population (for example 50,000–500,000 users) and replicated across AZs internally. A routing layer — often a stateless gateway consulting a cell-assignment table — maps tenant or user ID to cell; assignments are stable so data locality holds, and new users fill the newest cell. Cells are deployed independently, enabling canary-by-cell rollouts: ship to one cell, observe, then proceed cell by cell, so a bad release's blast radius is one cell by default.

```
blast_radius = users_per_cell / total_users    (1 of 50 cells ⇒ ≤2%)
cell capacity fixed ⇒ scale by adding cells, not growing cells
routing: tenant_id → cell_id (cached table, versioned)
```

Shuffle sharding strengthens isolation for shared resources: each tenant gets a random subset of workers or shards, so a noisy or attacked tenant overlaps few others. The costs are real: capacity fragmentation (each cell holds its own headroom), operational multiplication (fifty cells to patch, monitor, and keep config-identical — automation is mandatory), cross-cell features becoming hard (global search, cross-tenant analytics, shared leaderboards need separate aggregation pipelines), and cell migration when a tenant outgrows or must move for residency.

Cell sizing trades isolation against efficiency: smaller cells cap blast radius tighter but fragment capacity and multiply operations. The routing layer itself must not become the global single point the architecture exists to avoid — it should be stateless, cached, and far simpler than the cells it fronts.

## Worked example

Hypothetical: a collaboration SaaS with 5 million users runs 50 cells of 100,000 users each. A bad deploy corrupts a cache format and crashes cell 17's application tier: 2% of users see errors, the deploy halts automatically because canary-by-cell had only reached two cells, and rollback touches one cell. In the previous monolithic fleet, the same deploy would have rolled to all instances within minutes. The price is visible too: each cell runs at 55% peak utilisation to hold its own headroom, so total provisioned capacity is higher than a pooled fleet, and a global admin search now fans out to 50 cells. The company judged 2% blast radius worth the fragmentation.

## Comparisons & trade-offs

| Option | Strengths | Costs / when it loses |
|---|---|---|
| Cell architecture | Blast radius capped by construction; canary-by-cell deploys | Capacity fragmentation; ops multiplied; cross-cell features hard |
| Single pooled fleet | Maximum efficiency and simplicity; global features easy | Any failure or bad deploy can affect 100% of users |
| Regional silos only | Coarse isolation aligned with residency | Region still huge blast radius; no per-tenant containment |
| Shuffle sharding | Noisy-neighbour overlap minimised probabilistically | More complex routing; not full stack isolation |

## Failure modes & traps

- Cells sharing a global database, config service, or queue that re-couples them into one failure domain.
- Routing layer becoming a complex stateful single point of failure in front of otherwise isolated cells.
- Manual per-cell operations that drift config and versions across cells until no two cells behave alike.
- Cells sized too large to matter — four cells means 25% blast radius — or so small that fragmentation cost dominates.
- No cell migration path, so a tenant that outgrows its cell or needs residency movement faces a bespoke project.
- Cross-cell features bolted on with synchronous fan-out, reintroducing global coupling through the back door.

## Interview follow-ups

**Q1. How is a cell different from a shard?** A shard partitions data; a cell partitions the whole stack — compute, storage, queues, config, deploys — so failure and change blast radius are both capped.

**Q2. How do you choose cell size?** Balance blast-radius cap against capacity fragmentation and ops multiplication; fixed-size cells scale by adding cells.

**Q3. What about global features?** Build separate aggregation pipelines (search indexes, analytics) fed asynchronously from cells, never synchronous cross-cell fan-out on user paths.

**Q4. Does cell architecture replace multi-AZ?** No — each cell is itself multi-AZ internally; cells bound software/deploy blast radius, AZs bound facility failure.

## Cheat sheet

- blast_radius = 1 / number_of_cells; size cells to cap it (e.g. ≤2%).
- Full stack per cell; thin stateless routing by tenant/user ID.
- Canary-by-cell: bad deploys hurt one cell, halt automatically.
- Costs: capacity fragmentation, ops multiplication, hard global features.
- Shared global dependencies silently destroy cell isolation — audit them.

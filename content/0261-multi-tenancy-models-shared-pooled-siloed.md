---
title: Multi-tenancy models: shared, pooled, siloed
group: 13 · Architecture patterns
order: 261
---
# Multi-tenancy models: shared, pooled, siloed

## Definition
Multi-tenancy models describe how customers (tenants) share infrastructure: pooled/shared (all tenants in one application and database, separated logically by tenant ID), siloed (dedicated stack or database per tenant), and bridge/hybrid combinations — shared application with per-tenant databases, or pooled for small tenants and silos for large/regulated ones. The choice trades cost and operational simplicity against isolation, customisation, performance predictability, and compliance. It is one of the earliest and hardest-to-reverse SaaS architecture decisions, shaping data model, deployment, pricing tiers, and sales promises.

## Intuition
Pooling is why SaaS unit economics work: one system serving thousands of tenants at marginal cost near zero. Siloing is why enterprise deals close: dedicated resources, data residency, noisy-neighbour immunity, per-tenant upgrade timing. Most successful platforms end up hybrid, with the model itself becoming a pricing dimension — shared tier cheap, dedicated tier premium — provided tenant placement was designed in from the start.

## Diagram

```
Shared: [All tenants] --> [One stack, tenant_id rows]
Pooled: [Tenant groups] --> [Cells / shards]
Siloed: [One tenant] --> [Dedicated stack]   (cost vs isolation)
```

## How it works / Formal theory
**Pooled/shared.** One application fleet, shared tables with `tenant_id` (row-level security enforcement), shared caches/queues namespaced by tenant. Lowest cost per tenant, instant feature rollout to all, easy cross-tenant analytics. Risks: isolation bugs (missing tenant predicate = breach), noisy neighbours, one schema/version for everyone, per-tenant restore/erasure hard, blast radius fleet-wide.

**Siloed.** Per-tenant database, schema, or full stack (namespace/account per tenant). Strong isolation, per-tenant backup/restore, residency, customisation, upgrade scheduling, performance isolation. Costs: fleet management automation mandatory (provisioning, patching, monitoring thousands of stacks), higher baseline cost per tenant, cross-tenant analytics via ETL, slower feature rollout across versions.

**Bridge/hybrid.** Shared control plane and application, per-tenant data plane (database per tenant, app pooled) — or tiered: long tail pooled, enterprise siloed, with a tenant directory/placement service routing each tenant to its home and migration tooling between models. Cell architecture generalises this: tenants assigned to cells (full stack slices), bounding blast radius while keeping pooling economics within a cell.

**Decision factors.** Tenant count and size variance (10 enterprise tenants vs 100,000 SMBs), regulatory/residency requirements, customisation demands, data sensitivity, pricing power for dedicated tiers, operational maturity. Design invariants regardless of model: tenant context from authentication, tenant ID in every data access path and log/metric (bounded cardinality care), per-tenant quotas/rate limits, tenant-scoped backup/erasure story, and a placement directory abstraction so tenants can move models without code changes.

## Worked example
Hypothetical: a B2B SaaS grows from 200 to 20,000 tenants; top 20 tenants produce 60% of load and demand residency plus dedicated performance. Initial pooled design with tenant directory from day one enables evolution: long tail stays pooled across 8 cells (blast radius ≈ 2,500 tenants per cell), top tenants migrate to siloed databases with pooled app tier (bridge), two regulated tenants get full-stack silos in-region. Economics model: pooled cost ≈ $4/tenant/month infrastructure, siloed database ≈ $180/tenant/month, full silo ≈ $900 — priced into tiers accordingly (dedicated tier at premium). Migration tooling (dual-write, verification, cutover, rollback) built once and reused for cell rebalancing. Without the placement abstraction, the same evolution would have been a replatforming programme.

## Comparisons & trade-offs
| Model | Cost/tenant | Isolation | Customisation | Ops burden | Fits |
|---|---|---|---|---|---|
| Pooled (shared all) | Lowest | Logical (RLS) | None per tenant | Lowest | SMB long tail, uniform needs |
| Schema-per-tenant | Medium | Medium | Limited | Migrations × N | Mid-market, per-tenant restore |
| Bridge (pooled app, silo DB) | Medium-high | Strong data isolation | Data-level | Medium | Enterprise data demands |
| Full silo per tenant | Highest | Strongest | Full, incl. version timing | Fleet automation required | Regulated, large enterprise |
| Cells (pooled subsets) | Low-medium | Blast-radius bounded | Per-cell | Placement tooling | Scale + noisy neighbours |

## Failure modes & traps
- **No placement abstraction**, hardcoding pooled assumptions so enterprise silo demands require replatforming.
- **Tenant ID from client input** instead of authenticated context — isolation breach by parameter tampering.
- **Siloing without fleet automation**: 500 hand-managed stacks that never get patched uniformly.
- **Pooled without quotas/RLS enforcement**, one tenant or one bug affecting all.
- **Ignoring per-tenant lifecycle**: onboarding, offboarding/erasure, export, restore untested per model.
- **Pricing dedicated tiers below silo cost** because infra cost per tenant was never modelled.

## Interview follow-ups
**Q: Pooled or siloed to start?** A: Pooled with tenant directory/placement abstraction, RLS, and quotas — cheapest and fastest — while preserving the ability to silo tenants whose size or regulation demands it.

**Q: What is the bridge model?** A: Hybrid: shared application/control plane with per-tenant data plane, or pooled long tail plus siloed enterprise tenants. It prices isolation as a tier instead of forcing one model on everyone.

**Q: How do cells relate to tenancy models?** A: Cells partition pooled tenants into independent stack slices, bounding blast radius and noisy-neighbour impact while keeping pooling economics inside each cell.

**Q: Hardest part of migrating a tenant pooled→silo?** A: Data movement with minimal downtime: dual-write or CDC, verification/reconciliation, cutover with rollback, and updating the placement directory — tooling to build before the first enterprise deadline.

**Q: Per-tenant customisation without silos?** A: Configuration and feature flags per tenant in the pooled model; code-level customisation is what forces silos, so resist it until pricing justifies the tier.

## Cheat sheet
- Pooled = economics, logical isolation; silo = isolation/customisation, fleet-automation cost; bridge/cells hybridise.
- Tenant placement directory from day one so tenants can move models without replatforming.
- Tenant context from auth; RLS + quotas in pooled; namespaced cache/queues/search.
- Model cost per tenant per tier and price dedicated isolation accordingly.
- Lifecycle per model: onboard, export, erase, restore, migrate — tested, not assumed.

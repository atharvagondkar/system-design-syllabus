---
title: Tenant isolation and noisy-neighbour security
group: 11 · Security & privacy
order: 232
---
# Tenant isolation and noisy-neighbour security

## Definition
Tenant isolation is ensuring that in a multi-tenant system one customer's data, traffic, and failures cannot affect another's confidentiality, integrity, or availability. The noisy-neighbour problem is the availability/cost face of it: a tenant whose load, queries, or abuse consumes shared CPU, connections, IOPS, or rate-limit budget and degrades everyone else. Isolation is layered — identity (tenant context on every request), data (row-level, schema-level, or database-per-tenant), compute (quotas, bulkheads, cells), and network — and the right depth depends on regulation, tenant size variance, and willingness to pay.

## Intuition
An apartment building: shared plumbing and structure are economical, but each flat needs its own lock, its own meter, and a neighbour's flooded bathroom must not flood yours. Pooling is why SaaS margins work; isolation failures are why customers churn or regulators call. The design question is never 'isolated or not' but 'which resources are shared, what quota bounds each tenant's use of them, and what is the blast radius when one tenant misbehaves or is compromised?'

## Diagram

```
[Tenant A] --+--> [Shared app tier: quotas] --> [Data: tenant_id + RLS]
[Tenant B] --+    tenant context from token, never request body
```

## How it works / Formal theory
**Data isolation models.** Shared tables with `tenant_id` on every row (pooled): cheapest, easiest cross-tenant analytics, but every query must filter by tenant — one missing predicate is a breach. Enforce mechanically: row-level security policies in Postgres, ORM global scopes, and composite indexes leading with `tenant_id`; test with cross-tenant access attempts in CI. Schema-per-tenant: stronger separation, per-tenant backup/restore, but thousands of schemas strain migrations and connection pooling. Database/instance-per-tenant (silo): strongest isolation and per-tenant tuning, highest cost and fleet-management burden; often reserved for enterprise/regulated tenants in a hybrid 'bridge' model where large tenants get silos and the long tail pools.

**Compute and noisy neighbours.** Apply per-tenant quotas and rate limits (requests/s, concurrent requests, query cost units), bulkheads (separate thread/connection pools per tier), and fair queueing so one tenant's batch job cannot starve interactive traffic. Database neighbours are the hardest: a tenant's unindexed query or lock-holding transaction hurts all. Mitigations: statement timeouts, per-tenant connection caps via a proxy, read replicas for heavy tenants, workload management (resource groups), and moving known-heavy tenants to dedicated shards. Cache isolation: namespace keys by tenant and cap per-tenant memory, or one tenant evicts everyone's working set. Background jobs: per-tenant concurrency limits and priority classes.

**Security isolation.** Tenant context must come from the authenticated token, never from a client-supplied header or body field. Every object fetch checks ownership (defeating IDOR), background jobs carry tenant context explicitly, and admin/support tooling that crosses tenants is separately authenticated, audited, and time-boxed. Encryption with per-tenant keys (envelope encryption, KMS key per tenant for top tier) enables crypto-shredding on offboarding and limits breach scope. Backups/restores must be tenant-scoped: restoring one tenant must not roll back others, which pooled tables make genuinely hard — a common reason large tenants graduate to silos.

**Placement and cells.** Shard tenants across cells (each cell a full stack slice serving a subset); a cell failure or a poison tenant affects only its cell-mates. Rebalance by migrating tenants between cells with dual-write/cutover tooling built before it is urgently needed.

## Worked example
Hypothetical: a B2B SaaS has 20,000 tenants; the top 10 generate 55% of queries, and one tenant's nightly export once saturated the shared primary, pushing p99 for everyone from 180 ms to 4 s. Redesign: pooled Postgres with row-level security and `tenant_id`-leading indexes for the long tail; the top 50 tenants moved to dedicated shards (bridge model); per-tenant token-bucket limits (interactive 200 rps, export class 5 concurrent jobs, statement timeout 5 s interactive / 120 s batch on replicas); exports run against read replicas with per-tenant concurrency of 2. Capacity maths: if a shard sustains 30,000 simple queries/s at p99 200 ms and the long tail peaks at 90,000 qps, provision 4 pooled shards for headroom plus failover, keeping any single shard under ~60% peak utilisation so one tenant's 3x burst stays inside its quota rather than becoming everyone's outage. Cost rises roughly 30% versus one giant primary; the purchase is a bounded blast radius that can be sold as an enterprise tier.

## Comparisons & trade-offs
| Model | Isolation | Cost/tenant | Ops burden | Cross-tenant analytics | Fits |
|---|---|---|---|---|---|
| Shared table + tenant_id/RLS | Logical only | Lowest | Low | Easy | Long tail, uniform tenants |
| Schema-per-tenant | Medium | Medium | Migrations × N schemas | Harder | Mid-market, per-tenant restore |
| Database-per-tenant (silo) | Strong | Highest | Fleet automation required | ETL needed | Regulated/enterprise |
| Bridge (pool + silo for big) | Tiered | Balanced | Two paths to maintain | Mixed | Wide tenant-size variance |
| Cell architecture | Blast-radius bound | Medium | Placement/migration tooling | Per-cell aggregation | Large scale, noisy neighbours |

## Failure modes & traps
- **Trusting a client-supplied tenant ID** in a header/body instead of deriving it from the authenticated principal.
- **One query missing the tenant predicate** — enforce with RLS/ORM scopes and negative tests, not developer memory.
- **Global rate limits only**, so one tenant consumes the whole budget legally; limits must be per-tenant and per-class.
- **Shared cache without namespacing/quotas**: cross-tenant data leakage via key collision and eviction storms.
- **Background jobs losing tenant context**, writing results into the wrong tenant or bypassing quotas.
- **Support/admin backdoors** with standing cross-tenant access and no audit trail.
- **No per-tenant restore story** discovered during the first enterprise incident or GDPR erasure request.

## Interview follow-ups
**Q: Pooled or siloed for a new B2B SaaS?** A: Start pooled with tenant_id everywhere, RLS, and per-tenant quotas — cheapest and fastest — but design tenant placement (a tenant→shard directory) from day one so big/regulated tenants can graduate to silos without a rewrite.

**Q: How do you stop one tenant's query hurting everyone?** A: Layered: per-tenant rate/concurrency limits, statement timeouts, connection caps, batch work on replicas, resource groups, and ultimately moving heavy tenants to dedicated shards/cells. Measure per-tenant query cost to find offenders.

**Q: How do you test isolation?** A: Automated negative tests: authenticate as tenant A and attempt reads/writes/exports of tenant B's IDs across API, jobs, cache, and search indexes; plus RLS policy tests and audit-log review of cross-tenant admin access.

**Q: What does per-tenant encryption buy you?** A: Breach scoping (one key compromise exposes one tenant), crypto-shredding for offboarding/erasure, and a sellable enterprise control — at the cost of key-management scale and losing some server-side search/analytics over ciphertext.

**Q: When do cells beat simple sharding?** A: When you need the whole stack's blast radius bounded — deploys, config pushes, poison tenants, AZ failures — not just data placement. Cells cost duplicated capacity and placement tooling.

## Cheat sheet
- Tenant context from the token, never the request body; RLS/ORM scope enforces the predicate mechanically.
- Pooled (shared table) → schema → silo; bridge model puts big/regulated tenants in silos.
- Per-tenant quotas: rps, concurrency, query cost, statement timeout, cache memory, job parallelism.
- Namespace cache/search/queues by tenant; carry tenant context into async jobs.
- Cells bound blast radius; build tenant migration tooling before you need it.

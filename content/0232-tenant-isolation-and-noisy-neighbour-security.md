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

## Deep dive — derivations, edge cases and decision rules

**Derivation: utilisation, queueing, and why quotas must bind before saturation.** For a shared resource with service rate $\mu$ and aggregate arrival rate $\lambda$, utilisation is $\rho = \lambda/\mu$. Mean response time in the simplest queueing model grows as $1/(1-\rho)$, so latency is calm at $\rho = 0.5$ (factor 2), noticeable at $0.8$ (factor 5), and explosive at $0.95$ (factor 20). A noisy tenant matters precisely because it pushes $\rho$ into the steep region for everyone:

$$R \approx \frac{S}{1-\rho}, \qquad \rho = \frac{\sum_i \lambda_i}{\mu}$$

Per-tenant quotas cap each $\lambda_i$, converting an unbounded sum into a bounded one: with quota $q_i$ per tenant, worst-case $\rho_{\max} = \sum_i q_i / \mu$, and you provision $\mu$ so $\rho_{\max}$ stays below about 0.7 at peak. Fair queueing refines this: instead of hard caps that waste idle capacity, weighted fair sharing gives tenant $i$ at least share $w_i/\sum w$ when contended, but lets it borrow idle capacity when others are quiet — work-conserving isolation. The same maths applies per resource: connections, IOPS, cache memory, and job slots each have their own $\mu$, and the binding one is whichever saturates first, often database connections or lock contention rather than CPU. Head-of-line blocking is the discrete version: one tenant's 120 s query holding a connection from a pool of 100 removes 1% of pool capacity for its duration; ten such queries remove 10%.

**Second hypothetical example.** Hypothetical: a shared Postgres primary sustains $\mu = 20{,}000$ simple queries/s; 5,000 pooled tenants peak at $\lambda = 12{,}000$ qps ($\rho = 0.6$, latency factor 2.5). One tenant launches an unthrottled sync adding 6,000 qps: $\rho = 0.9$, factor 10, so everyone's p99 roughly quadruples even though total load rose only 50%. With a per-tenant quota of 400 qps for the pooled tier, that tenant is capped, $\rho$ stays near 0.62, and its excess requests queue or shed at the gateway. Sensitivity: if tenant count doubles to 10,000 at the same per-tenant peak, baseline $\lambda$ doubles to 24,000 qps, exceeding $\mu$ outright — quotas alone cannot fix aggregate over-subscription; you must shard or raise $\mu$. If $\mu$ doubles via a larger instance, $\rho$ halves to 0.3 and the noisy tenant's 6,000 qps only reaches $\rho = 0.45$, but cost doubles for all hours to insure against one tenant's bursts, whereas quotas cost nothing when idle. If quota halves to 200 qps, legitimate bursty tenants see throttling, so quotas need burst allowances (token bucket depth) sized to normal variance.

**Edge cases beyond the basics.** (1) *Tenant-ID type confusion:* integer vs string tenant IDs, or case-sensitive slugs, letting one tenant's context match another's rows in some code path. (2) *Search and analytics replicas* built without tenant filtering, leaking through a secondary index even when the primary store is correct. (3) *Shared sequence/ID enumeration* revealing other tenants' activity volume and enabling ID guessing. (4) *Noisy neighbour via locks and vacuum:* a tenant's long transaction blocks vacuum, bloating tables for all. (5) *Cost neighbour:* a tenant whose usage is legal but unprofitable — egress or AI-token spend exceeding its subscription. (6) *Offboarding residue:* backups, logs, caches, and search indexes retaining a departed tenant's data beyond erasure. (7) *Support impersonation* without expiry becoming standing cross-tenant access.

**Decision rules.** If tenant sizes vary by orders of magnitude, then use the bridge model, because pooling the whale with minnows makes quotas either useless or punitive. If regulation demands data residency or dedicated keys, then silo those tenants, because logical filtering cannot satisfy physical-separation requirements. If a resource saturates before CPU (connections, IOPS), then quota that resource explicitly, because CPU limits will not protect it. If bursts are legitimate and uncorrelated, then use token buckets with burst depth plus fair queueing, because hard caps waste idle capacity. If one tenant repeatedly hits quotas, then offer a dedicated shard as a paid tier, because isolation is a product feature with real cost. If you cannot restore or erase a single tenant, then fix that before enterprise sales, because the first incident will demand it.

### Sources
- [PostgreSQL row security policies](https://www.postgresql.org/docs/current/ddl-rowsecurity.html)
- [AWS tenant isolation](https://docs.aws.amazon.com/whitepapers/latest/saas-architecture-fundamentals/tenant-isolation.html)

## Cheat sheet
- Tenant context from the token, never the request body; RLS/ORM scope enforces the predicate mechanically.
- Pooled (shared table) → schema → silo; bridge model puts big/regulated tenants in silos.
- Per-tenant quotas: rps, concurrency, query cost, statement timeout, cache memory, job parallelism.
- Namespace cache/search/queues by tenant; carry tenant context into async jobs.
- Cells bound blast radius; build tenant migration tooling before you need it.

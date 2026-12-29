---
title: 'Design a multi-tenant natural-language analytics (BI copilot) platform'
group: 17 · Latest AI systems design
order: 514
---
# Design a multi-tenant natural-language analytics (BI copilot) platform

> 17.5 Analytics platforms & BI copilots (2026)

## Definition

A multi-tenant natural-language analytics platform lets many customer organisations ask questions over their own governed data and receive evidence-bearing answers, with strict isolation between tenants. The design integrates five planes: ingestion (batch, CDC, streaming) into warehouse or lakehouse storage; a semantic and metrics layer holding governed definitions per tenant; an agent plane that plans, links schema, compiles structured queries and validates execution; a serving plane routing across cache, pre-aggregations and warehouse under cost quotas; and a governance plane for identity, row-level security, audit, evals and degradation monitoring. The hard parts are not the chat surface but tenant isolation through every cache and log, cost control under adversarially vague questions, and answers that stay reproducible as definitions and data change.

> Evidence note: built from public LinkedIn posts paraphrased 2026-12-29; author claims are labelled unverified and are starting points, not authority. Worked examples use hypothetical numbers, labelled as such, unless a source is named. Text-to-SQL and semantic-layer mechanics are covered in the earlier structured-data lessons; this page covers the product, analytical and platform layer above single-query answering.

## Intuition

Picture a shared building where each tenant has a locked archive, a librarian who only fetches from that archive, and a meter on every photocopy. The shared parts — elevators, security desk, building rules — are the platform; the archives, definitions and access lists are per-tenant. Failures happen at the seams: a shared photocopier cache, a librarian who takes the tenant name from the visitor's say-so instead of the security desk, a meter nobody reads until the warehouse bill arrives. Design the seams first and the chat last.

## How it works / Formal framework

- **Identity and tenant context from the server, never the model.** Authenticated session resolves tenant, user, roles and row-level-security scope server-side; the model and browser never supply tenant identity. Every downstream call — catalogue retrieval, compilation, cache, warehouse session, logs — carries the resolved context, and policy checks run before query generation, not after.
- **Per-tenant semantics over shared machinery.** Metric definitions, dimensions, synonyms and access rules are tenant-scoped artefacts with versions and owners; the compiler, validator and router are shared. Decide isolation tier per customer: shared warehouse with row-level security, per-tenant schemas/databases, or customer-cloud deployment for regulated tenants.
- **Agent plane with bounded execution.** Planner, schema linking, structured metric queries, deterministic compilation, validation (read-only, allowlists, limits, timeouts, dry-run cost), repair loops with meaning-preservation rules, deterministic stats and chart tools. Step and bytes-scanned budgets per question; partial answers labelled.
- **Serving plane: cache, pre-aggregation, warehouse.** Freshness-aware routing with tenant-safe cache keys (tenant, access scope, definition version, filters, window, grain, freshness epoch), pre-aggregations at common grains, materialised certified metrics, warehouse for the long tail. Concurrency and cost quotas per tenant prevent noisy neighbours.
- **Evidence, audit and reproducibility.** Every answer stores question, resolved scope, definition versions, compiled query, data as-of, freshness state, cost and claim classification. Audit logs are tenant-partitioned; replaying an answer reproduces it or explains which input changed.
- **Evals and degradation monitoring as platform services.** Golden sets per tenant archetype, leakage canaries, schema-drift detection breaking semantic models, definition-change impact reports, correction-rate and cost-per-correct-answer dashboards. Model or prompt changes roll out behind eval gates per tenant tier.

The quantitative spine is:

$$\text{cost per correct answer}=\frac{\text{LLM}+\text{warehouse scan}+\text{serving}}{\text{graded-correct answers}}\qquad p95\ \text{latency}\approx\text{link}+\text{compile}+\text{route}+\text{execute}$$

Latency is dominated by execution routing, not token generation, for most questions — cache and pre-aggregation hit rate move p95 more than model choice. Cost per correct answer, sliced per tenant, is the unit-economics number that pricing and quotas must defend.

## Diagram

```text
Authenticated request -> server-resolved tenant + access scope
        |
        v
Catalogue + semantic layer (per-tenant definitions, versions)
        |
        v
Agent: plan, link, structured query, compile, validate
        |
        v
Router: tenant-safe cache / pre-agg / materialised / warehouse
        |
        v
Evidence bundle + audit record + cost attribution
        |
        v
Evals, leakage canaries, drift and correction monitoring
```

## Worked example

Hypothetical worked example (illustrative numbers only). A platform serves 300 tenants and 10,000 business users (hypothetical), peak 40 questions per second at Monday 9am. Routing: 40% result cache, 35% pre-aggregations, 17% materialised metrics, 8% warehouse scans capped by per-tenant bytes budgets. p95 answer latency is 2.4 seconds for cached/pre-aggregated paths and 9 seconds for warehouse paths, shown to users as progressive status rather than a spinner (hypothetical). A tenant-leak canary asks identical questions under two tenants every five minutes and diffs results; a definition publish invalidates cache by version and triggers golden-set replay for affected tenants. The design review's hardest argument is not the agent — it is whether logs, traces and eval sets are tenant-partitioned with the same rigour as data, because they contain questions and numbers too.

## Comparisons & trade-offs

| Approach | Strength | Weakness | When it wins |
|---|---|---|---|
| Shared warehouse + row-level security | Cheapest, simplest operations | Blast radius if policy or cache errs | Standard SaaS tenants |
| Per-tenant schema/database | Stronger isolation, per-tenant tuning | Operational sprawl, migration cost | Large or regulated tenants |
| Customer-cloud deployment | Data never leaves customer boundary | Upgrade and support burden | Banks, public sector, strict residency |
| Free-form SQL agent per tenant | Fast to launch | Ungoverned definitions, cost and leak risk | Prototypes, analyst-assist only |

Deployment mapping: AWS (S3/Redshift or Athena, Bedrock, IAM row-level controls), GCP (BigQuery with row-level security, Vertex AI, Looker semantic models), Azure (Synapse/Fabric, Azure OpenAI, Entra ID). The architecture is portable; identity propagation and warehouse-native security are the per-cloud work.

## Failure modes & traps

- Tenant identity taken from model output, request body or browser state.
- Shared result cache or semantic cache keyed without tenant and access scope.
- Logs, traces and eval sets leaking questions and numbers across tenants.
- No per-tenant cost/concurrency quotas; one vague question scans a petabyte.
- Definition changes without versioning, cache invalidation or answer reproducibility.
- Row-level security added as model-written filters instead of enforced predicates.

## Interview follow-ups

**1. How do you guarantee tenant isolation?**
Server-resolved identity, policy before generation, enforced access predicates, tenant-safe cache keys, partitioned logs/evals, and leakage canaries with alerting.

**2. How do you control warehouse cost?**
Dry-run estimates, bytes-scanned budgets per question/tenant/team, routing to cache and pre-aggregations, confirmation UX for expensive questions, concurrency quotas.

**3. Freshness from minutes to a day per dataset?**
Per-metric freshness SLAs with ingestion matched to decision latency, as-of shown in answers, stale behaviour warn/degrade/refuse by tier.

**4. A definition changes. What breaks?**
Version publish invalidates cache, golden sets replay, affected answers remain reproducible under old version, owners get impact reports.

**5. Regulated tenant wants data in their cloud?**
Customer-cloud deployment tier: agent and semantic layer inside their boundary, platform control plane sends versions and receives only agreed telemetry.

## Mastery check

- Draw the five planes with tenant context flowing through each.
- Specify isolation tiers and when each is justified.
- Design routing, quotas and tenant-safe caching.
- Make answers reproducible under definition and data change.

## Sources

- Sajjad M Khan, 2026-12-27, seed post: an AI analytics platform is not LLM + database (governed foundation, semantic layer, validated queries, analytical correctness, access control, monitoring) — https://lnkd.in/p/dGPHwT6d (author claims unverified)
- GyaanSetu AI, date not verified in snippet, intent-to-semantic, server-side access context, row-level security, query budgets, tenant-leak tests — https://www.linkedin.com/posts/gyaansetu-ai_%F0%9D%97%94%F0%9D%97%9C-%F0%9D%97%94%F0%9D%97%BB%F0%9D%97%AE%F0%9D%97%B9%F0%9D%98%86%F0%9D%98%81%F0%9D%97%B6%F0%9D%97%B0%F0%9D%98%80-%F0%9D%97%A5%F0%9D%97%BC%F0%9D%98%84-%F0%9D%97%9F%F0%9D%97%B2%F0%9D%98%83%F0%9D%97%B2%F0%9D%97%B9-activity-7486990139127275520-VF1_ (author claims unverified)
- Anatoliy Ponomarenko, date not verified in snippet, connection, metadata and semantics layers; metadata without semantics gives correct SQL, wrong answer — https://www.linkedin.com/posts/aeponomarenko_a-month-ago-i-said-stop-building-mcp-servers-activity-7450865181871636480-AQZr (author claims unverified)
- Nilesh Tiwari, date not verified in snippet, designing an AI analytics assistant: schema + metric retrieval, why basic text-to-SQL fails — https://www.linkedin.com/pulse/designing-ai-analytics-assistant-top-sql-database-nilesh-tiwari-yl7cc (author claims unverified)
- Cube documentation, semantic layer, access policies and pre-aggregations (primary source) — https://docs.cube.dev/docs/introduction
- Snowflake documentation, Cortex Analyst and semantic views (primary source) — https://docs.Snowflake.com/user-guide/snowflake-cortex/cortex-analyst
- Re-verify fast-changing vendor, library and pricing claims against primary documentation; treat reported numbers as author claims until replicated on your own data and questions.

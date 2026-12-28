---
title: Data lineage and cataloguing
group: 14 · Data engineering for systems
order: 284
---
# Data lineage and cataloguing

> 14.2 Serving data & ML features · Priority P2

## Definition

A data catalogue is the searchable inventory of datasets — what exists, who owns it, what it means, how fresh and trustworthy it is. Data lineage is the graph of dependencies between datasets, pipelines, dashboards, and models: which inputs produced this table, and what breaks downstream if it changes. Together they answer the two questions that dominate data-team life: "can I trust and use this data?" and "what will this change break?"

## Intuition

As datasets multiply into thousands, tribal knowledge collapses: nobody knows which of five `revenue` tables is canonical, or whether dropping a column breaks a board dashboard. Catalogue plus lineage is the map and the wiring diagram. The intuition is the same as code search and dependency graphs for software — applied to data assets whose consumers are often invisible.

## Diagram

```
[Tables/pipelines] --> [Lineage graph: upstream -> downstream]
                              |
                              v
                    [Catalog: owner, schema, freshness, PII tags]
```

## How it works / Formal theory

Lineage is captured at three granularities: **table-level** (job A reads X, writes Y), **column-level** (Y.revenue derives from X.amount × X.fx_rate), and **record/run-level** (this partition came from that source snapshot). Capture mechanisms: SQL parsing of transformation code, orchestrator metadata (Airflow/Dagster asset graphs), warehouse query logs, and open standards (OpenLineage events emitted by jobs, Marquez/DataHub/Atlan as backends). Catalogue metadata combines technical facts (schema, partitions, freshness, quality scores) with human context (owner, description, glossary terms, sensitivity classification, SLA).

```
impact analysis = downstream transitive closure of changed node
blast radius ~= count of downstream dashboards/models/exports weighted by criticality
freshness SLA breach propagation: upstream delay -> downstream staleness forecast
trust score inputs: owner present, tests passing, freshness, usage, documentation
```

The operational payoffs: pre-change impact analysis in CI (schema change PR lists affected downstream assets), root-cause tracing during incidents (walk upstream from broken dashboard to failed job), compliance evidence (where does PII flow, which exports contain it), and discovery (search by business term, filter by certified datasets). Column-level lineage is what makes PII flow analysis and precise impact possible; table-level alone over-alerts and gets ignored.

## Worked example

Hypothetical: an engineer proposes renaming `orders.total` to `orders.total_usd` and dropping legacy `orders.total_eur`. Lineage query returns downstream: 14 dbt models, 3 executive dashboards, 1 ML feature table, 2 reverse-ETL syncs to the CRM. Column-level detail shows only 4 models actually read `total_eur`; the rest read `total`. Migration plan is scoped accordingly: dual-publish both names for two weeks, update the 4 models and dashboards, verify via query logs that reads of the old column reach zero, then drop. Without lineage, the team either freezes the schema forever out of fear or breaks the board dashboard on Monday morning. Catalogue side: the orders table is marked certified, owner named, freshness SLA 1 h, quality checks passing — analysts find and trust it instead of building a sixth revenue table.

## Comparisons & trade-offs

| Capture method | Accuracy | Coverage | Effort |
| --- | --- | --- | --- |
| SQL parsing | High for SQL estates | Misses code-based transforms | Low, automated |
| Orchestrator metadata | High at table level | Only orchestrated jobs | Low if adopted |
| Query-log mining | Reflects real usage | Noisy, includes ad-hoc | Medium |
| Manual documentation | Rich context | Rots immediately | High, unscalable |
| OpenLineage instrumentation | High, standard | Needs job integration | Medium |

Catalogue platforms (DataHub, Atlan, Alation, Unity Catalog, Data Catalog) differ mainly in automation depth and governance workflow, not in the underlying graph model.

## Failure modes & traps

- **Stale lineage** from un-instrumented jobs (a notebook writing a production table) creating false confidence; coverage metrics and write-access governance matter.
- **Table-level-only impact analysis** alerting 200 owners for every change until everyone ignores it; column-level precision keeps signal usable.
- **Catalogue as documentation graveyard**: descriptions written once, never updated; automate technical metadata, keep human fields minimal and owned.
- **No ownership enforcement**: unowned datasets cannot be trusted or fixed; require owner + SLA for certified tier.
- **Lineage without action**: graph exists but schema changes still ship without impact checks in CI; wire it into the workflow.
- Sensitivity tags not propagated downstream, so PII copies lose their classification — lineage should inherit tags automatically.

## Interview follow-ups

**Q: How do you capture lineage for Spark/Python jobs, not just SQL?** A: OpenLineage emitters in job frameworks, orchestrator asset metadata, and storage-level audit logs as backstop; accept table-level where column-level is impractical.
**Q: Impact analysis in CI — how?** A: Schema/model change triggers downstream closure query; affected owners notified, breaking changes blocked until migration plan or dual-publish exists.
**Q: Catalogue adoption problem — why would analysts use it?** A: Make it the fastest path to trusted data: search quality, certified badges, freshness/quality visible, query snippets; mandate only for certification, not discovery.
**Q: PII compliance use case?** A: Column lineage from source PII fields through transforms to exports; erasure and access-review workflows traverse the graph.
**Q: Build vs buy?** A: Open-source DataHub/Marquez plus OpenLineage covers most; buy when governance workflow and support outweigh licence cost.

## Deep dive — derivations, edge cases and decision rules

Lineage is a directed graph, and its two headline operations have opposite cost shapes. Impact analysis is a transitive closure: with average out-degree $d$, the downstream set within depth $h$ grows like $d^h$ until it saturates the graph, so a change near a popular source table can implicate a large fraction of the estate within a few hops. Coverage is the dual problem: if each edge is captured with probability $c$, a path of length $h$ is fully captured with probability $c^h$, so even 95% edge coverage leaves a five-hop path intact only about 77% of the time. Apparent completeness at the edge level therefore overstates end-to-end traceability, and the honest metric is path coverage for the assets that matter.

$$
|\text{downstream within } h| \lesssim \frac{d^{h+1}-1}{d-1}, \qquad P(\text{path of length } h \text{ fully captured}) = c^{h}
$$

Column-level lineage changes the effective out-degree: a table with 80 columns feeding 20 models may have only three models reading the one column being changed, so column precision prunes the closure by an order of magnitude and converts an alert everyone ignores into a list someone acts on. The cost is capture complexity — parsing SQL semantics, tracking column references through views, CTEs, and star expansions — which is why table-level capture is the floor and column-level is earned where change frequency or PII risk justifies it.

**Second example (hypothetical).** An estate has 8,000 tables with average out-degree 3.2. A change to a core customer table reaches at most about $3.2 + 3.2^2 + 3.2^3 + 3.2^4 \approx 151$ assets within four hops before overlap trims it — a large but reviewable blast radius at table level. If only 6% of those assets actually read the changed column, column-level analysis cuts the review list to about 9 owners. Capture coverage is 92% of edges; a five-hop PII trace is then complete with probability $0.92^5 \approx 66\%$, meaning a third of such traces have a silent gap. Sensitivity check: doubling average out-degree to 6.4, as happens when a shared dimension table gains consumers, pushes four-hop reach toward roughly 1,800 assets and makes table-level alerts unusable, while column-level lists grow far more slowly; halving coverage gaps — raising $c$ from 92% to 96% — lifts five-hop path completeness from 66% to about 82%, a bigger trust gain than any catalogue UI improvement, because the graph's value is bounded by its missing edges.

Edge cases beyond stale capture: dynamically generated SQL and temporary tables that break static parsing, leaving gaps exactly in complex pipelines; view-on-view chains where column lineage must expand through layers and star selects obscure which columns flow; notebooks and ad-hoc jobs writing production tables outside orchestration, creating shadow lineage no parser sees; renames that sever identity, so the graph treats the renamed table as new and orphanages its history unless stable asset IDs survive renames; ML features and prompt templates as downstream consumers that lineage tools built for tables do not model; sensitivity tags inferred by classifiers with false negatives, where an untagged PII column propagates without its warning label; and ownership metadata that names a departed employee, making the catalogue confidently wrong about who to page.

Decision rules: if change alerts are being ignored, then invest in column-level precision before more capture breadth, because alert fatigue, not coverage, is the binding constraint. If PII or regulatory tracing is the use case, then measure path coverage $c^h$ for critical assets and close gaps on those paths first, because average edge coverage hides broken traces. If a dataset is certified, then require owner, freshness SLA, and quality checks as catalogue fields enforced in CI, because a badge without enforcement decays into decoration. If shadow writes exist, then govern write access so production tables can only be written by instrumented jobs, because lineage cannot capture what the platform allows to bypass it. If the estate is small and stable, then orchestrator metadata plus SQL parsing suffices, because platform cost should scale with graph size and change rate.

### Sources

- [OpenLineage documentation — lineage event standard](https://openlineage.io/docs/)
- [DataHub documentation — metadata platform features](https://docs.datahub.com/docs/features)

## Cheat sheet

- Catalogue = inventory + ownership + trust signals; lineage = dependency graph.
- Column-level lineage enables precise impact analysis and PII flow tracing.
- Capture automatically: SQL parsing, orchestrator metadata, OpenLineage events.
- Wire impact analysis into CI; notify downstream owners before breaking changes.
- Propagate sensitivity tags and freshness expectations along the graph.
- Certified tier: owner, SLA, tests, documentation — everything else is exploratory.

---
title: Query planning, indexes and N+1 in app code
group: 5 · Databases
order: 89
---
# Query planning, indexes and N+1 in app code

> 5.1 Relational internals · Priority P1
## Definition

Query planning is the database choosing how to execute a SQL statement — which indexes to use, join order and algorithm (nested loop, hash, merge), scan types, and sort strategies — based on cost estimates derived from table statistics. Index selectivity (the fraction of rows a predicate matches) drives those choices. The N+1 problem is the application-side counterpart: an ORM or naive loop issues one query to fetch a list, then one extra query per item for related data, turning a single join or batched fetch into hundreds of round trips. Both topics are about the same skill: predicting how many rows and round trips a data access pattern really costs.

## Intuition

The planner is a route planner with imperfect traffic data. It estimates each route's cost from statistics — row counts, distinct values, histograms — and picks the cheapest-looking plan. When statistics are stale or predicates are correlated in ways it cannot see, it confidently picks a terrible route: a sequential scan where an index was needed, or nested loops over a million rows. N+1 is the application equivalent of driving to the shop separately for every item on the list: each trip is fast, the total is absurd, and the fix is one trip with a list — a join, an `IN` query, or eager loading.

## Diagram

```text
Query --> Planner (stats: selectivity, histograms) --> Plan
             index scan vs seq scan, join order/method, sort
N+1 trap: 1 query for 100 orders + 100 lazy customer queries
Fix: join / batch fetch (IN list) / eager loading; check EXPLAIN.
```

## How it works

**Reading EXPLAIN.** `EXPLAIN` shows the planned tree with estimated rows and cost; `EXPLAIN ANALYZE` executes and shows actual rows and time per node. The diagnostic gold is estimate-vs-actual divergence: estimated 10 rows, actual 500,000 means statistics or selectivity assumptions are wrong, and every decision above that node is suspect. Watch for sequential scans on large tables in OLTP paths, nested loops with huge inner-loop counts, sorts spilling to disk, and index scans returning a large fraction of the table (random heap fetches usually lose to a sequential scan beyond roughly 5–20% of rows, depending on caching and correlation).

**Selectivity and statistics.** Selectivity of `col = value` ≈ 1 / distinct values, refined by histograms and most-common-value lists. Composite-index usefulness follows column order and predicate shape. Correlated columns (city and postcode) fool the planner's independence assumption, underestimating combined selectivity; extended statistics (Postgres) or index redesign fix it. `ANALYZE` refreshes statistics; after bulk loads, stale stats are a top cause of sudden plan regressions. Parameterised queries add another wrinkle: generic plans chosen without seeing parameter values can be wrong for skewed distributions.

**Join algorithms.** Nested loop: for each outer row, probe inner via index — great when outer is small and inner indexed. Hash join: build a hash table on the smaller side, probe with the larger — great for large unsorted equi-joins, memory-hungry. Merge join: both sides sorted, single pass — great when indexes provide order or data is huge. The planner picks based on estimated sizes, which is why bad estimates cascade.

**N+1 mechanics and fixes.** Classic shape: fetch 100 orders (1 query), then lazily load each order's customer (100 queries). At 1 ms per round trip that is 100 ms of pure latency, plus connection-pool occupancy; across a service boundary it is far worse. Fixes: eager loading / `JOIN FETCH`, batched `WHERE id IN (...)` loading (DataLoader pattern in GraphQL), or a deliberate denormalised read model. Detection: log query counts per request in development, set a budget (e.g. alert above 20 queries/request), and use ORM strict-loading modes that raise on lazy access.

```
-- N+1: 1 + 100 queries
SELECT * FROM orders WHERE status='open' LIMIT 100;
SELECT * FROM customers WHERE id = ?;   -- x100

-- batched: 2 queries
SELECT * FROM orders WHERE status='open' LIMIT 100;
SELECT * FROM customers WHERE id IN (/* 100 ids */);
```

**Pagination trap.** `LIMIT 20 OFFSET 100000` forces the database to produce and discard 100,000 rows. Keyset (cursor) pagination — `WHERE (created_at, id) < (?, ?) ORDER BY created_at DESC, id DESC LIMIT 20` — seeks directly via index and stays fast at any depth.

## Worked example (hypothetical)

Hypothetical: an orders API lists 50 orders with customer names and item counts. The ORM lazy-loads customer and items per order: 1 + 50 + 50 = 101 queries. At a measured 0.8 ms average per query including pool checkout, that is ~80 ms added latency and 101x the database round trips; at 500 requests/sec the database fields 50,500 queries/sec for this endpoint alone. Fix with one query joining customers and a grouped count of items, or two batched queries: latency drops to ~2–3 ms and query volume to 1,000/sec. Separately, EXPLAIN ANALYZE on the orders filter shows a sequential scan estimating 200 rows but returning 2 million because statistics predate a bulk import; running ANALYZE flips the planner to the `(status, created_at)` index and the query drops from 900 ms to 4 ms. Both fixes are diagnosis, not hardware.

## Comparisons & trade-offs

| Pattern | Round trips | DB work | Risk |
|---|---|---|---|
| Lazy N+1 | 1 + N (+N per relation) | Tiny queries, huge count | Latency, pool exhaustion |
| Join / eager load | 1 | One planned query | Row duplication, wide rows |
| Batched IN / DataLoader | 2–3 | Few indexed lookups | Manual assembly code |
| Denormalised read model | 1 | Precomputed | Sync lag, storage duplication |
| Keyset pagination | 1 per page | Index seek | No random page access |
| OFFSET pagination | 1 per page | Scan + discard offset | Degrades with depth |

## Failure modes & traps

- **Stale statistics after bulk loads** flipping plans to sequential scans in production.
- **Estimate-vs-actual blindness:** reading EXPLAIN without ANALYZE, or ignoring row-estimate divergence.
- **ORM lazy loading in loops and serializers** — N+1 often hides in template/JSON rendering, not explicit code.
- **Over-eager loading:** joining five collections multiplies rows cartesian-style; batch instead.
- **Functions on indexed columns** (`date(created_at) = ...`) defeating index use; rewrite as range predicates.
- **Missing index on foreign keys** making joins and cascade deletes scan; Postgres does not auto-create FK indexes.
- **OFFSET pagination** on deep pages quietly becoming the slowest query in the system.

## Interview follow-ups

**Q: How do you diagnose a slow query?** A: EXPLAIN ANALYZE, compare estimated vs actual rows per node, find the first big divergence, then check statistics, indexes, and predicate shape before touching hardware.

**Q: What is N+1 and how do you fix it?** A: One list query plus per-item relation queries; fix with joins/eager loading or batched IN/DataLoader, and guard with per-request query budgets.

**Q: When does the planner choose a sequential scan over an index?** A: When the predicate matches a large fraction of the table, making random heap fetches more expensive than one sequential pass — often the correct choice.

**Q: Nested loop vs hash join?** A: Nested loop for small outer side with indexed inner; hash join for large equi-joins where building a hash table beats repeated probes.

**Q: Why is deep OFFSET slow and what replaces it?** A: The database must generate and discard offset rows; keyset/cursor pagination seeks by last-seen key values instead.

## Deep dive — derivations, edge cases and decision rules

The planner's index-versus-scan decision is a cost inequality. A sequential scan costs about $N_{\text{pages}}$ sequential page reads. An index scan returning fraction $s$ of $N$ rows costs the tree descent plus $sN$ index entries plus heap fetches; with correlation $c$ between index order and heap order, distinct heap pages touched range from $sN_{\text{pages}}$ (perfectly correlated, fetches coalesce) toward $\min(N_{\text{pages}}, sN)$ (uncorrelated, nearly one page per row). Postgres models this with per-page random and sequential cost constants (`random_page_cost` default 4.0, `seq_page_cost` 1.0, historically calibrated for spinning disk; on SSD/NVMe random cost nearer 1.1–2.0 is often appropriate). The crossover selectivity $s^{*}$ where index and scan costs equal therefore depends on cache residency and those constants: with everything cached, CPU per tuple dominates and index scans win to higher $s$; with cold cache and uncorrelated order, $s^{*}$ can be under 1%. This is why copying cost settings between hardware generations silently changes plans.

Selectivity estimation multiplies predicate selectivities under an independence assumption: for predicates with selectivities $s_1$ and $s_2$, estimated combined selectivity is $s_1 s_2$. If the columns are positively correlated (city and postcode, status and closed-at), true selectivity may be $10$–$100\times$ the estimate, and the planner picks nested loops expecting 10 rows and getting 10,000 — the estimate-versus-actual divergence in `EXPLAIN ANALYZE` is exactly this error made visible. Join cost formulas follow the same pattern: nested loop costs about $N_{\text{outer}} \times \text{probe cost}$, hash join about $N_{\text{build}} + N_{\text{probe}}$ plus hash-table memory, merge join about sorting both sides unless indexes supply order; every one is evaluated with estimated cardinalities, so one bad estimate cascades into join order, algorithm, and memory decisions above it.

$$
C_{\text{seq}} \approx N_{\text{pages}}\,c_{\text{seq}}, \qquad C_{\text{idx}} \approx \text{descent} + sN\,c_{\text{tuple}} + \text{heap pages}(s,c)\,c_{\text{rand}}, \qquad \hat{s}_{12} = s_1 s_2 \ \text{(independence)}
$$

**Second worked example (hypothetical).** Take a hypothetical support-ticket dashboard: 80 million tickets, query "open tickets for team $X$ created in the last 7 days, newest first, limit 50", run 200 times/sec. Team $X$ owns 2% of tickets and the 7-day window is 1% of history, so independence estimates $80\text{M}\times 0.02\times 0.01 = 16{,}000$ rows before the limit — but if team $X$ is the team handling a current outage, its tickets skew recent and the true count is 400,000. With a composite index $(\text{team\_id}, \text{status}, \text{created\_at DESC})$, the query descends once and reads 50 entries in order: $\approx 0.1$ ms regardless of the skew, because `LIMIT` plus ordered index makes cost independent of total matches. Without the status column in the index, it must scan team $X$'s recent entries filtering status in the heap; if only 1 in 500 is open, fetching 50 open tickets means $\approx 25{,}000$ heap fetches — three orders of magnitude worse, same query text. Sensitivity on the N+1 side: rendering each ticket's assignee and customer via lazy loading adds $2\times 50=100$ queries per dashboard load; at 200 loads/sec that is 20,000 extra queries/sec, and at 0.5 ms each it consumes 10 CPU-seconds/sec of database time — batching into two `IN` queries cuts it to 400 queries/sec. The dashboard's real budget is round trips and heap fetches, both countable before writing code.

Edge cases: prepared-statement generic plans are chosen without parameter values, so a plan optimal for the average team can be catastrophic for the outage team; skewed distributions may need custom plans or query rewrites. Statistics targets that are too low blur histograms for skewed columns. Index-only scans silently degrade to heap fetches when the visibility map is stale after bulk updates — vacuum state becomes query performance. ORM eager loading of multiple collections multiplies rows (joining 50 tickets $\times$ 20 comments $\times$ 5 tags returns 5,000 rows to deduplicate in memory), so batching beats joining once collections multiply. Connection-pool queueing masquerades as slow queries: measured latency includes waiting for a connection, which no index fixes.

Decision rules: diagnose with `EXPLAIN ANALYZE` and treat any node where actual rows differ from estimated by more than $\approx 10\times$ as the root cause to fix first (statistics, extended statistics for correlated columns, or predicate rewrite). Set `random_page_cost` to match storage (about 1.1–2.0 for SSD/NVMe with good caching) and re-check plans after changing it. Budget queries per request — for example alert above 20 — and enforce it in tests, because N+1 regressions arrive via innocent serializer changes. Prefer composite indexes ordered equality-columns-then-range/order for `LIMIT` queries so cost is independent of match count. Use keyset pagination once offset exceeds a few thousand rows; page cost should not grow with page number.

### Sources

- [PostgreSQL using EXPLAIN](https://www.postgresql.org/docs/current/using-explain.html)
- [PostgreSQL planner statistics](https://www.postgresql.org/docs/current/planner-stats.html)

## Cheat sheet

- EXPLAIN ANALYZE: hunt estimate-vs-actual row divergence first.
- Selectivity decides index vs scan; refresh stats after bulk changes.
- N+1 = 1+N round trips; batch with IN/DataLoader or join; budget queries/request.
- Keyset pagination over OFFSET for deep pages.

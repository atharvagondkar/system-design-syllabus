---
title: Schema migrations at scale (expand–contract)
group: 5 · Databases
order: 113
---
# Schema migrations at scale (expand–contract)

> 5.3 Database types & specialised stores · Priority P1
## Definition

Schema migration at scale is evolving a live database's structure — adding columns, renaming, changing types, splitting tables — without downtime, while old and new application versions run simultaneously. The expand–contract pattern (parallel change) sequences this safely: expand the schema to support both old and new shapes, migrate data and code gradually, then contract by removing the old shape once nothing uses it. It replaces the single breaking DDL statement with a multi-deploy choreography designed around lock behaviour, backfill load, and rollback at every step.

## Intuition

Renovating a bridge while traffic flows: you do not close the bridge, demolish, and rebuild; you add a temporary lane (expand), shift traffic gradually, verify the new structure carries load, then remove the old lane (contract). A naive `ALTER TABLE ... RENAME COLUMN` is closing the bridge: every running application instance referencing the old name breaks instantly, and on a huge table the DDL may lock writes for minutes. Expand–contract accepts more steps and temporary duplication in exchange for never breaking running code and always having a way back.

## Diagram

```text
Expand: add nullable column / new table (metadata-only, fast)
Backfill: batched, throttled, resumable; dual-write new code
Contract: switch reads, drop old column in later release
Index: CREATE INDEX CONCURRENTLY; constraints NOT VALID then validate.
```

## How it works

**The pattern, concretely** — renaming `users.name` to `users.full_name`:

1. **Expand:** add nullable `full_name` column (fast, metadata-only in modern Postgres for nullable/no-default or constant-default adds). Deploy code that writes both columns, reads old.
2. **Backfill:** copy `name` → `full_name` for existing rows in small batches (throttled, resumable), while dual writes keep new rows correct. Triggers or CDC can maintain sync instead of application dual writes.
3. **Switch reads:** deploy code reading `full_name`, still writing both. Verify consistency (counts, checksums, sampled diffs).
4. **Contract:** deploy code writing only `full_name`; later, drop `name` in a separate, final migration once rollback to old code is no longer needed.

Each step is backward and forward compatible with adjacent code versions, so rolling deploys and rollbacks stay safe.

**Lock behaviour.** Postgres DDL takes ACCESS EXCLUSIVE locks, but many operations are fast metadata changes if done right: adding a nullable column, adding a column with constant default (PG11+), creating indexes `CONCURRENTLY`, adding constraints as `NOT VALID` then validating separately. Dangerous operations: adding a column with volatile default (table rewrite), changing column type (rewrite + lock), adding a validated foreign key/check constraint directly (scan under lock), non-concurrent index builds on hot tables. Set `lock_timeout` on migrations so DDL queues fail fast instead of blocking all traffic behind them — a queued ACCESS EXCLUSIVE lock blocks every subsequent query on the table.

```
safe:    ADD COLUMN nullable / constant default; CREATE INDEX CONCURRENTLY;
         ADD CONSTRAINT ... NOT VALID; then VALIDATE CONSTRAINT
danger:  ALTER TYPE (rewrite); volatile DEFAULT; direct FK validation;
         RENAME/DROP while old code runs
backfill: UPDATE ... WHERE id BETWEEN ? AND ?  (batches, throttled, resumable)
```

**Backfill discipline.** Batch by primary-key ranges, commit per batch, throttle by replication lag and database load, make it idempotent and resumable, and watch WAL volume — backfilling 500M rows generates enormous WAL and replica lag if unthrottled. For very large tables, tools like pgroll, gh-ost (MySQL), or pt-online-schema-change manage shadow-table copy plus change streaming.

**Application compatibility window.** During migration, old and new code coexist (rolling deploys, mobile clients on old API versions, background jobs). Schema must serve all of them; API/versioning discipline and feature flags coordinate the switch. Contract step waits until metrics prove old shape usage is zero.

**Rollback thinking.** Expand steps are trivially reversible; contract steps (dropping columns/tables) are the point of no return and deserve a bake period, backups, and explicit sign-off. Data migrations that transform values irreversibly need the original preserved until verified.

## Worked example (hypothetical)

Hypothetical: splitting `orders.customer_address` (free text) into structured columns on a 300M-row table, zero downtime. Expand: add nullable `addr_city`, `addr_pin`, etc.; deploy dual-write parsing new addresses into both forms. Backfill: batch 10,000 rows per transaction by ID range, throttled to keep replica lag under 2 seconds; 300M rows at an effective 50,000 rows/sec takes ~100 minutes, run off-peak with progress checkpointing. Verify: row counts, null rates, sampled parse comparisons; rows failing parse go to a quarantine table for manual handling, not silent nulls. Switch reads behind a feature flag, monitor error rates, then contract: stop writing free text, wait a week, drop the column with lock_timeout set. Total elapsed days, user-visible downtime zero, rollback possible until the final drop.

## Comparisons & trade-offs

| Approach | Downtime | Risk | Effort | Best fit |
|---|---|---|---|---|
| Direct breaking DDL | Lock duration | Breaks running code | Low | Small tables, maintenance windows |
| Expand–contract | None | Low per step | High, multi-deploy | Production at scale |
| Shadow table + CDC (gh-ost/pgroll) | None (cutover blip) | Medium, tool-managed | Medium | Huge tables, complex changes |
| Dual-write in app | None | Divergence if buggy | Medium | When triggers/CDC unavailable |
| Trigger-based sync | None | Hidden logic, perf cost | Medium | Keeping copies in sync during backfill |

## Failure modes & traps

- **DDL lock queue pile-up:** migration waiting for ACCESS EXCLUSIVE blocks all queries behind it; always set lock_timeout.
- **Table-rewrite operations** (type change, volatile default) on huge tables under lock.
- **Unthrottled backfill** saturating I/O, WAL, and replicas — the migration causes the outage.
- **Contracting too early:** dropping old columns while old code/jobs/clients still use them.
- **Dual-write divergence** from code paths that forget one side; prefer triggers/CDC or verify continuously.
- **Non-concurrent index creation** on hot tables blocking writes for the build duration.

## Interview follow-ups

**Q: What is expand–contract?** A: Add new shape alongside old, dual-write/backfill, switch reads, then remove old shape — each step compatible with running code, no downtime, rollback until contract.

**Q: Which Postgres DDL is safe online?** A: Nullable/constant-default column adds, concurrent index builds, NOT VALID constraints validated later; rewrites and direct validation under lock are the dangers.

**Q: How do you backfill 300M rows safely?** A: Small PK-range batches, throttled by replica lag/load, resumable and idempotent, with verification and quarantine for bad rows.

**Q: Why set lock_timeout on migrations?** A: A queued exclusive lock blocks all traffic behind it; failing fast and retrying beats a self-inflicted outage.

**Q: When do you contract?** A: After metrics prove old-shape usage is zero and a bake period passes; dropping is the irreversible step deserving explicit care.

## Deep dive — derivations, edge cases and decision rules

Migration safety reduces to two quantities: how long an exclusive lock is held, and how much extra write load the transition injects. For DDL that queues behind running transactions, the damage is not the lock duration itself but the queue that forms behind it: if the table serves $\lambda$ queries/s and the DDL waits $t_w$ for its ACCESS EXCLUSIVE lock, roughly $\lambda t_w$ queries pile up, and they then drain at the database's spare capacity. With `lock_timeout` set to $\tau$, worst-case pile-up is bounded by $\lambda \tau$, which is why a short timeout converts an unbounded outage into a retryable failure. Backfill cost has a similar closed form. Copying $N$ rows in batches of $b$ with per-batch cost dominated by WAL generation $w$ bytes per row gives total WAL $Nw$ and, if throttled to a fraction $f$ of the replica's apply capacity $v_{apply}$, a minimum duration

$$
T_{backfill} \ge \frac{N w}{f \, v_{apply}}, \qquad \text{lag}_{replica} \approx \frac{\text{unapplied WAL}}{v_{apply}}
$$

Dual-write amplification compounds this: during the transition every logical write touches old and new shapes, so write volume roughly doubles on the migrated columns, and any index on the new column adds its own maintenance. The expand phase is cheap precisely because metadata-only DDL has $t_w$ measured in milliseconds; the contract phase is dangerous because dropping a column is irreversible even though it is also fast.

**Second worked example (hypothetical).** Consider a hypothetical rename-and-retype on a 900M-row events table, distinct from the address-splitting case above: converting `amount_cents` (integer) to a `numeric` column with a new name, on a primary whose replicas apply WAL at 40 MB/s. Each backfilled row generates about 250 bytes of WAL including index updates, so total WAL is $900\text{M} \times 250 \approx 225$ GB. Throttling to $f = 0.25$ of apply capacity (10 MB/s) to keep replica lag under a couple of seconds implies $T \ge 225\text{ GB} / 10\text{ MB/s} \approx 6.3$ hours; running unthrottled at the primary's 80 MB/s generation rate would finish in under an hour but build roughly $(80-40)\text{ MB/s} \times 3{,}600\text{ s} \approx 144$ GB of replica backlog, hours of lag, and likely replica disconnection. Sensitivity: batch size barely changes total WAL, but batches of 1,000 rows commit 900,000 times and add commit overhead, while batches of 100,000 hold row locks and snapshot horizons long enough to block vacuum and bloat the table; 5,000–20,000 rows per batch is the usual sweet spot. If dual-write is implemented with a trigger instead of application code, divergence risk falls but every write pays trigger overhead, measurable as a few percent of write latency — acceptable during a days-long transition, worth removing at contract time.

Edge cases hide in defaults and constraints. Adding a column with a volatile default such as `random()` forces a table rewrite under lock in older versions and still surprises teams. Adding a `NOT NULL` column without a default fails on existing rows; the safe path is nullable, backfill, add a `CHECK ... NOT VALID`, validate, then set `NOT NULL`. Foreign keys added directly scan and lock both tables; `NOT VALID` plus `VALIDATE CONSTRAINT` takes only a weaker lock for the scan. Unique indexes built non-concurrently block writes for the whole build, and a failed concurrent build leaves an invalid index that still costs write overhead until dropped. Backfills that update rows in primary-key order but skip recently modified rows create a verification gap unless the predicate re-checks a version or timestamp. Long-running transactions anywhere on the table — including idle analytics sessions — block DDL and vacuum alike, so migration windows must hunt them down first.

Decision rules with thresholds: set `lock_timeout` to 1–5 s and retry DDL with backoff, never queue unboundedly; abort and investigate if DDL cannot acquire its lock after, say, 20 retries, which signals a long transaction to kill or wait out. Throttle backfills to keep replica lag below 2–5 s and primary CPU below about 70%, pausing automatically when either threshold trips. Require verification before switching reads: row-count equality, null-rate comparison, and checksum or sampled-diff mismatch below an agreed bound such as 0.001%, with mismatches quarantined rather than silently accepted. Keep the old shape for at least one full deploy cycle plus a bake period of days for high-traffic tables, and treat contract as a separate change with its own review. If the table exceeds roughly a billion rows or the change needs a type rewrite, prefer shadow-table tooling with change streaming over in-place backfill, because WAL volume, not elapsed time, becomes the binding constraint.

### Sources

- [PostgreSQL ALTER TABLE documentation](https://www.postgresql.org/docs/current/ddl-alter.html)
- [PostgreSQL CREATE INDEX documentation](https://www.postgresql.org/docs/current/sql-createindex.html)## Cheat sheet

- Expand → dual-write/backfill → switch reads → verify → contract.
- Concurrent indexes, NOT VALID constraints, lock_timeout on all DDL.
- Backfills batched, throttled, resumable; watch replica lag and WAL.
- Contract last, after bake period; it is the point of no return.

---
title: Data corruption and logical-failure recovery
group: 10 · Reliability & SRE
order: 216
---
# Data corruption and logical-failure recovery

## Definition

Data corruption is damage to stored data's correctness — bit rot, buggy writes, bad migrations, malicious or accidental deletion — while logical failures are validly-formatted but wrong data produced by software defects, such as double-charging, mispriced orders, or a job overwriting good records with stale ones. Recovery differs fundamentally from crash recovery: replicas faithfully copy corruption, so redundancy does not help; only point-in-time backups, transaction logs, and the ability to identify and surgically repair affected records restore correctness. Detection speed determines blast radius, because corruption spreads through downstream systems the longer it lives.

## Intuition

A crashed server announces itself; corrupted data lies quietly and gets backed up, replicated, and reported on as if true. The nightmare scenario is discovering weeks later that a pricing bug wrote wrong values, by which time backups have rotated, downstream aggregates absorbed the error, and nobody can say exactly which records are tainted. Defence is therefore layered: prevent bad writes with constraints and validation, detect anomalies quickly, and keep immutable history deep enough to rewind past the moment things went wrong.

## Diagram

```
[Bad write / bug] --> [Corrupted data] --> [Reconciliation detects]
                            |                     |
                            v                     v
                   [Immutable backups] --> [Restore / repair records]
```

## How it works / Formal theory

Prevention: database constraints, foreign keys, check constraints, and invariants enforced at write time; schema migrations with expand-contract and backfill verification; idempotency keys preventing duplicate effects; soft deletes and audit trails making destructive operations reversible. Detection: reconciliation jobs comparing independent sources (ledger vs payment provider, aggregates vs raw events), invariant monitors (balances never negative, counts monotonic), checksums and scrubbing for bit rot, and anomaly alerts on write patterns — a job suddenly updating 100× its normal rows is corruption in progress.

```
recovery options: PITR to timestamp T (pre-corruption) + replay good writes after T
surgical repair: identify affected set via audit log / event history, rewrite corrected values
detection lag × write rate = corrupted record count (blast radius)
```

Recovery strategies trade completeness against downtime. Point-in-time recovery restores the database to just before corruption, losing or requiring replay of legitimate writes after that point — viable when the corruption moment is known and recent. Surgical repair keeps the system live, using event logs or audit trails to enumerate affected records and apply compensating corrections, essential when corruption is old or interleaved with good data. Event-sourced and append-only designs shine here: state can be rebuilt by replaying events excluding the bad ones, and the log itself is the audit trail.

Backups must be immutable or versioned with retention beyond plausible detection lag — if corruption is found after 30 days but backups rotate at 14, recovery is impossible. Restore drills verify backups actually work, and backup access is separated from production credentials so ransomware or a compromised admin cannot delete both.

## Worked example

Hypothetical: a deployment bug causes a nightly job to overwrite customer discount tiers with a default value. Reconciliation comparing tier distribution day-over-day alerts after the second night: 40,000 records affected, detection lag 36 hours. Because every write is audit-logged with before/after values, the team enumerates exactly the job's writes, restores prior tiers surgically without downtime, and replays legitimate tier changes made in the window from the same log. Point-in-time restore to before the first run was the fallback but would have lost 36 hours of orders. The audit trail, built for compliance, became the recovery mechanism — a common and happy accident worth designing for deliberately.

## Comparisons & trade-offs

| Option | Strengths | Costs / when it loses |
|---|---|---|
| Point-in-time recovery | Clean known-good state; conceptually simple | Loses/replays writes after T; downtime; needs corruption timestamp |
| Surgical repair via audit log | No downtime; preserves interleaved good data | Needs complete audit trail and precise affected-set identification |
| Event replay excluding bad events | Rebuilds state from truth; bad logic fixable then replayed | Requires event-sourced design; replay time and side effects managed |
| Restore from backup only | Last resort; works when all else fails | Data loss to backup age; useless if corruption predates retention |

## Failure modes & traps

- Replicas and backups faithfully preserving corruption, with retention shorter than detection lag, leaving no clean copy.
- Hard deletes with no audit trail, making accidental or malicious deletion unrecoverable and unprovable.
- Reconciliation absent, so logical corruption is discovered by customers or auditors weeks later at maximum blast radius.
- Restore never drilled: backups exist but are corrupt, incomplete, or take ten times longer than the RTO assumes.
- Production credentials able to delete backups, so ransomware or a compromised account destroys both copies.
- Fixing the bug but not the data, leaving wrong values to poison aggregates and decisions indefinitely.

## Interview follow-ups

**Q1. Why don't replicas protect against corruption?** Replication copies logical writes faithfully, including wrong ones; only history — backups, PITR, audit logs, event streams — enables rewinding.

**Q2. PITR or surgical repair?** PITR when corruption moment is known and recent; surgical repair when corruption is old or interleaved with good writes and audit data identifies the affected set.

**Q3. How do you detect logical corruption fast?** Reconciliation against independent sources, invariant monitors, and write-pattern anomaly alerts; detection lag sets blast radius.

**Q4. How long should backup retention be?** Longer than plausible detection lag for silent corruption, with immutable/versioned copies and drilled restores.

## Deep dive — derivations, edge cases and decision rules

Logical corruption recovery is governed by detection lag versus retention. If corruption begins at time $t_0$, is detected at $t_d$, and backups or audit logs are retained for $R$, surgical recovery is possible only while $t_d-t_0<R$ with margin for investigation time; beyond that, the last clean copy has aged out and recovery becomes reconstruction from external records. This inequality sizes retention: retention must exceed worst credible detection lag, which is set by reconciliation frequency, not by backup convenience. Point-in-time recovery cost also has structure: restoring to $t_0$ and replaying legitimate writes from $t_0$ to $t_d$ takes time proportional to write volume in the window, so long detection lags make PITR slower exactly when it is most needed. Audit-log surgical repair inverts this: work is proportional to the number of corrupted records, not total writes, which is why complete before/after audit trails are the cheapest insurance. Checksums and scrubbing address the physical layer with a similar rate argument: if bit rot strikes blocks at rate $r$ per byte-year and scrubbing reads the dataset every $T$, expected undetected corrupt blocks grow with $rT$, so scrub interval is chosen to keep that product far below one per replica set, with redundancy to repair from.

$$t_d-t_0 < R, \qquad Work_{PITR}\propto \lambda_w (t_d-t_0), \qquad Work_{surgical}\propto N_{corrupted}$$

Invariants are detection accelerators: a reconciliation that runs hourly bounds $t_d-t_0$ for the quantities it checks, converting an unbounded lag into a designed parameter.

**Second example (hypothetical).** A billing system writes 2 million rows/day, retains 35 days of backups and audit logs, and reconciles invoice totals against the payment provider daily. A bug silently zeroes tax amounts on invoices from one region, about 8,000 rows/day; reconciliation flags it after 2 days, so 16,000 rows need surgical repair from audit before-images, a few hours of work with no downtime. Sensitivity: if reconciliation ran monthly instead of daily, detection lag could reach 30 days, corrupted rows 240,000, and retention of 35 days leaves almost no investigation margin — the same bug becomes an existential recovery. If write volume doubles, PITR replay time doubles while surgical repair cost is unchanged, strengthening the case for audit-based repair as scale grows.

Edge cases beyond retention and untested restores: corruption in the audit log itself, or audit entries written by the same buggy code path they are meant to incriminate; derived data — caches, search indexes, aggregates, ML features — that remains poisoned after the source is repaired, requiring explicit invalidation; corruption that is semantically valid, passing constraints and checksums because the values are plausible but wrong; backups that restore successfully but to a schema version the current code cannot read; and legal or regulatory duties triggered by the corruption itself, where recovery must preserve evidence rather than overwrite it. Clock skew is another: PITR to a timestamp assumes timestamps order events correctly across services, which fails when writers' clocks disagree.

Decision rules: if detection depends on customer reports, then add reconciliation before buying more backup retention, because bounding $t_d-t_0$ helps every recovery method. If audit logs capture before/after values for critical tables, then prefer surgical repair over PITR, because its cost scales with damage rather than total write volume. If retention is shorter than worst credible detection lag plus investigation time, then extend retention or shorten reconciliation intervals, because the inequality, not preference, decides recoverability. If derived stores exist, then include their rebuild or invalidation in the recovery plan, because repairing the source alone leaves poisoned copies serving users. If backups share credentials or accounts with production, then isolate them with separate access control, because the event that corrupts production must not be able to delete the way back.

### Sources
- [PostgreSQL Documentation — Continuous Archiving and Point-in-Time Recovery](https://www.postgresql.org/docs/current/continuous-archiving.html)
- [Amazon RDS — Restoring a DB Instance to a Specified Time](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/USER_PIT.html)

## Cheat sheet

- Corruption replicates; history (PITR, audit log, events) is the cure.
- blast radius = detection lag × write rate; reconcile to detect fast.
- Constraints, idempotency, soft deletes prevent; checksums catch bit rot.
- Retention > detection lag; immutable backups, separate credentials, drilled restores.
- Surgical repair needs audit before/after values for the affected set.

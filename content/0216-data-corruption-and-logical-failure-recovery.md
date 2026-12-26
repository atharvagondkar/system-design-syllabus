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

## Cheat sheet

- Corruption replicates; history (PITR, audit log, events) is the cure.
- blast radius = detection lag × write rate; reconcile to detect fast.
- Constraints, idempotency, soft deletes prevent; checksums catch bit rot.
- Retention > detection lag; immutable backups, separate credentials, drilled restores.
- Surgical repair needs audit before/after values for the affected set.

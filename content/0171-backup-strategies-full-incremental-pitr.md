---
title: Backup strategies: full/incremental, PITR
group: 8 · Storage & files
order: 171
---
# Backup strategies: full/incremental, PITR

## Definition
A backup strategy defines what copies of data are taken, how often, where they are kept, and how restore works. Full backups copy everything; incremental backups copy changes since the last backup; differential backups copy changes since the last full. Point-in-time recovery (PITR) combines a base backup with continuous archiving of the write-ahead log so the database can be restored to any moment within the retention window, not just backup times.

## Intuition
Backups exist for the day something deletes, corrupts, or encrypts production data — including the backup system's own operators. The only number that matters is whether a restore succeeds within the time the business can tolerate, to a point recent enough to lose acceptable data. A backup that has never been restored is a hypothesis, not a backup.

## Diagram

```
[DB] --base backup--> [Object storage: full + incrementals]
  |--- WAL archive (continuous) ---> [WAL segments]
  Restore = base backup + replay WAL to target time (PITR)
```

## How it works / Formal theory
For databases, physical base backups (file-level copy of data directory, e.g. pg_basebackup, volume snapshots) plus WAL archiving enable PITR: restore base, replay WAL to target timestamp/transaction. Logical backups (pg_dump, mysqldump) are portable across versions but slow to restore at scale. The 3-2-1 rule: 3 copies, 2 media/types, 1 offsite — modern form adds immutability/air-gap (3-2-1-1-0: one immutable or offline, zero errors verified). Key parameters:

```
RPO = max data loss = time between last recoverable point and incident
RTO = time to restore service
restore_time ≈ base_size / restore_bandwidth + WAL_replay_volume / replay_rate
```

Incremental chains restore by applying full + each incremental in order; long chains are slow and fragile, so synthetic fulls merge incrementals into a new full server-side. Snapshots (EBS, RDS automated backups) are fast and incremental at block level but live in the same account/provider blast radius unless copied cross-region/account with immutability locks (S3 Object Lock, vault lock). Backup windows, throttling, and replica-based backups avoid loading the primary. Encryption with keys stored separately from backups, and restore drills on a schedule, complete the system.

## Worked example
Hypothetical: a 4 TB Postgres database, WAL generation 20 GB/day. Nightly logical dump takes 6 hours and restore takes 10 hours — RPO 24 hours, RTO 10 hours, both unacceptable. PITR design: daily physical base backup to object storage (incremental, ~200 GB changed/day), continuous WAL archiving every minute. RPO becomes ~1 minute. Restore: fetch 4 TB base at 1 GB/s effective ≈ 67 minutes, replay up to 24 hours of WAL (20 GB at 100 MB/s replay ≈ 200 seconds). RTO ≈ 75 minutes. Retention 14 days of PITR plus weekly fulls kept 90 days in a separate account with Object Lock. Quarterly restore drills verify the whole path; the drill that fails in peacetime is the one that saves the incident.

Retention policy balances recovery needs against cost and legal duties: daily points for two weeks, weekly for a quarter, monthly for a year is a common grandfather-father-son pattern. Each retained point must remain restorable, which for PITR means keeping the base backup and every WAL segment from that base to the target time; deleting a middle segment silently breaks all later points, so retention tooling must understand chains, not just file ages.

## Comparisons & trade-offs

| Strategy | Backup cost | Restore speed | RPO | Notes |
|---|---|---|---|---|
| Full only | High each time | Fast, single set | Backup interval | Simple, storage-heavy |
| Incremental | Low | Slow chain | Interval | Chain fragility |
| Differential | Grows until next full | Full + one diff | Interval | Middle ground |
| Snapshot (block) | Low, incremental | Very fast | Snapshot interval | Same blast radius unless copied |
| PITR (base + WAL) | Base + log shipping | Base + replay | Seconds–minutes | Database gold standard |
| Logical dump | CPU-heavy | Slow at scale | Interval | Portable, selective restore |

## Failure modes & traps
- Backups in the same account/region as production; ransomware or account compromise takes both.
- Never testing restores; discovering corrupt backups or missing WAL segments during the incident.
- PITR retention shorter than the time to notice corruption: you can only restore to already-corrupted points.
- Backup jobs silently failing for weeks without alerting on last-successful-backup age.
- Restoring over production without a target environment plan, or restoring without replaying to before the bad transaction.
- Encryption keys backed up with the data, or lost entirely, making backups unreadable.
- Backup load on the primary causing production latency spikes.

## Interview follow-ups
**Q1: RPO 5 minutes, RTO 1 hour for a 4 TB DB. Design?** Continuous WAL archiving (RPO ~1 min), frequent incremental base backups, restore bandwidth sized so base fetch + replay fits the hour, drills to prove it.
**Q2: Snapshot vs backup — difference?** Snapshots are fast block-level copies in the same system; backups are independent, retained, often immutable copies. Snapshots become backups when copied offsite with retention and locks.
**Q3: Ransomware encrypted prod and backups in same account. Prevention?** Separate account, immutable Object Lock/vault lock, MFA-delete, air-gapped copy, least-privilege backup credentials.
**Q4: How far back must PITR retention go?** Longer than worst-case detection time for corruption/deletion, plus margin; then longer-retention fulls beyond that.

## Cheat sheet
- RPO = data loss window; RTO = restore duration; design to both.
- PITR = base backup + WAL replay to any timestamp in retention.
- 3-2-1-1-0: 3 copies, 2 media, 1 offsite, 1 immutable/offline, 0 unverified.
- Restore time = base fetch + log replay; drill it quarterly.
- Separate account + immutability locks against ransomware.
- Alert on age of last successful backup, not just job failures.

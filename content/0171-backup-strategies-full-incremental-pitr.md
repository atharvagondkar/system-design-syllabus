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

## Deep dive — derivations, edge cases and decision rules

PITR correctness rests on log sequence numbers, not wall-clock time. A base backup taken with `pg_basebackup` is not a consistent snapshot by itself: files are copied at different moments while transactions commit. Consistency is recovered because the backup records a start LSN and an end LSN, and replaying every WAL record from the start LSN to at least the end LSN brings all pages to a state that existed at one instant. Formally, if the base copy spans LSNs $[L_0, L_1]$ and the archive contains an unbroken chain of segments covering $[L_0, L_t]$, then recovery to any target $L_t \ge L_1$ is sound; a single missing segment anywhere in that interval makes every later target unreachable, even if 99% of segments survive. That chain property is why retention must be expressed as "keep the oldest base plus all WAL since it", never as independent file ages. Restore time decomposes as

$$T_{restore} = \frac{S_{base}}{B_{fetch}} + \frac{V_{WAL}(L_0 \to L_t)}{R_{replay}} + T_{promote}$$

where $R_{replay}$ is usually CPU-bound on a single recovery process, so replaying a week of WAL can dominate even when fetching the base is fast. This is the quantitative argument for frequent base backups: each new base resets $V_{WAL}$, trading backup storage and I/O for a bounded replay term. Incremental base backups (PostgreSQL 17's incremental backup, or block-level snapshots) shrink $S_{base}$ fetched, but add a merge step whose cost grows with chain length, exactly like incremental file backups. The failure probability of a chain of $n$ incrementals each independently intact with probability $p$ is $p^n$; at $p = 0.999$ and $n = 30$ that is $0.970$, a 3% chance the restore fails when needed, which is why synthetic fulls that collapse chains server-side are worth their compute.

Hypothetical second example: a 600 GB MySQL database using binary logs, generating 90 GB of binlog per day because of a batch ETL job, with RPO 1 minute and RTO 30 minutes. A weekly full plus binlog replay fails the RTO: worst-case replay is $6 \times 90 = 540$ GB, and at a measured replay rate of 40 MB/s that alone is 3.75 hours. Taking a physical base backup every 6 hours bounds replay to 22.5 GB, about 9.4 minutes, and fetching 600 GB at an effective 800 MB/s takes 12.5 minutes, giving roughly 24 minutes including promotion — inside the RTO with little margin. Sensitivity: if ETL volume doubles, replay doubles to about 19 minutes and the design breaches; the fix is not faster disks but a base every 3 hours, or excluding the ETL schema from the transactional database so its churn never enters the binlog. Storage cost of the 6-hourly bases, kept 3 days as incrementals averaging 8% churn, is about $600 + 11 \times 48 \approx 1.1$ TB, trivial against the RTO risk it removes.

Edge cases cluster around time and identity. Restoring "to 14:03" is ambiguous across time zones and clock skew; recovery targets should be transaction IDs or LSNs where possible, with timestamps only as a search aid. A base backup taken from a replica with `hot_standby` feedback settings can still be valid, but a backup taken during a timeline switch after promotion needs the new timeline's history file archived too, or replay stops at the fork. Logical dumps have their own trap: a dump taken with `--single-transaction` is consistent, but sequences, large objects, and unlogged tables behave differently — unlogged tables are truncated on recovery by design, which surprises teams who stored session state there. Encryption keys rotated since the backup must remain available for the full retention window; key deletion is backup deletion.

Decision rules: set base-backup frequency so worst-case replay is under one third of RTO, leaving fetch and promotion the rest. Keep PITR retention at least twice your realistic corruption-detection time, and never under 7 days for production. Alert when the age of the last archived WAL segment exceeds $2\times$ the archive timeout, and when last successful restore drill is older than one quarter. Prefer incremental chains shorter than 7 links before a synthetic full. If restore bandwidth cannot fetch the base within half the RTO, pre-stage a warm copy in the recovery region rather than hoping for faster network during an incident.

### Sources
- [PostgreSQL continuous archiving and PITR](https://www.postgresql.org/docs/current/continuous-archiving.html)
- [Amazon RDS point-in-time recovery](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/USER_PIT.html)## Cheat sheet
- RPO = data loss window; RTO = restore duration; design to both.
- PITR = base backup + WAL replay to any timestamp in retention.
- 3-2-1-1-0: 3 copies, 2 media, 1 offsite, 1 immutable/offline, 0 unverified.
- Restore time = base fetch + log replay; drill it quarterly.
- Separate account + immutability locks against ransomware.
- Alert on age of last successful backup, not just job failures.

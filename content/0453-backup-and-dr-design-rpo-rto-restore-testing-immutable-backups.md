---
title: Backup and DR design: RPO/RTO, restore testing, immutable backups
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 453
---
# Backup and DR design: RPO/RTO, restore testing, immutable backups

> 18.5 Reliability, DR, compliance & FinOps · Priority P0

## Definition

Backup and disaster recovery design guarantees data can be restored within stated RPO (maximum data loss, in time) and RTO (maximum restore duration) after deletion, corruption, ransomware or regional loss. Immutable backups, isolated vaults and tested restores separate a DR plan from a backup hope.

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           |  RPO/RTO, restore testing, immutable   |
           |                backups                 |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

Backups fail silently and restores fail loudly. The discipline is: automate capture, lock copies against the same credentials that run production, and rehearse restoration until timing is measured fact. Ransomware changed the threat model — attackers delete backups first, so immutability and isolation are now baseline.

## How it works

Design elements:
- **Coverage inventory**: every data store classified by tier with RPO/RTO; backup policies assigned centrally (AWS Backup policies, GCP backup plans / Backup and DR service, Azure Backup policies) so new resources inherit protection by tag.
- **Immutability and isolation**: S3 Object Lock / Backup Vault Lock, GCS retention policies, Azure immutable vaults with soft delete; copies in a separate account/project/subscription with different credentials; cross-region copies for regional loss; air-gapped or logically air-gapped vaults for ransomware.
- **Point-in-time recovery**: continuous WAL/transaction-log backup for databases (Aurora/RDS PITR, Cloud SQL PITR, Azure SQL PITR) enabling restore to any second in the window; snapshots for volumes/images; versioning on object storage.
- **Restore testing**: scheduled automated restore drills into isolated environments, application-level validation (row counts, checksums, smoke queries), timed against RTO; results reported like SLOs.
- **Encryption and keys**: backups encrypted with CMK; key loss equals backup loss, so key backup/escrow and cross-region key strategy are part of the design.

```
backup_window_feasibility: data_change_rate × retention ≤ vault_capacity; restore_time ≈ data_size / restore_throughput + validation_time
3-2-1 rule, modernised: 3 copies, 2 media/accounts, 1 offsite/immutable — plus tested restores
```

Application-consistent vs crash-consistent snapshots: databases and queues need quiescing or log-based recovery; a crash-consistent VM snapshot of a database is a corruption lottery. Dependencies restore in order: identity, network, data, app tiers, queues with replay/idempotency handling for messages processed after the restore point.

Governance closes the loop: backup coverage and restore-test results reported to risk owners monthly, exceptions (stores without immutable copies, drills overdue) tracked like security findings with owners and dates. New data stores cannot reach production without a tier classification and backup policy attached — enforced in the landing zone, not by checklist. Insurance and regulatory conversations increasingly ask for exactly this evidence: immutable copies, isolated credentials, timed restore drills. The organisations that recover from ransomware in days rather than weeks are the ones that rehearsed restoration as an operational routine long before the incident.

## Worked example

Hypothetical fintech: payments DB tier-0 (RPO 1 min, RTO 30 min), analytics tier-2 (RPO 24 h, RTO 24 h). Payments: continuous PITR + cross-region replica + hourly immutable snapshots to isolated vault account with 35-day retention and vault lock; restore drill monthly into sandbox, timed at 22 minutes including validation queries. Analytics: daily snapshots, lifecycle to archive, restore tested quarterly. Ransomware tabletop: production credentials compromised, backups in vault account unreachable with those credentials, restore from immutable copy predating intrusion — detection time determines how far back clean restore points must reach, hence retention beyond typical dwell time. Metrics reported: backup success rate, restore drill pass rate and duration, coverage % of tier-0 stores.

Restore throughput must be measured at production data volumes, since archive-tier retrieval and cross-region transfer rates, not snapshot size alone, determine whether the RTO is achievable.

## Comparisons & trade-offs

| Dimension | AWS | GCP | Azure |
|---|---|---|---|
| Central policy | AWS Backup policies | Backup and DR, backup plans | Azure Backup policies |
| Immutability | Vault Lock, S3 Object Lock | Retention/bucket lock | Immutable vault, soft delete |
| DB PITR | RDS/Aurora PITR | Cloud SQL/AlloyDB PITR | Azure SQL PITR |
| Cross-region copy | Backup copy jobs | Cross-region backup vaults | Geo-redundant vaults, CRR |
| Restore testing | Restore testing plans | Backup/DR drills | Restore drills, Site Recovery test failover |

## Failure modes & traps

Backups succeeding, restores failing (corrupt, incomplete, untested); backup credentials same as production admin; retention shorter than attacker dwell time; snapshots of encrypted volumes whose keys were deleted; restore order dependencies discovered mid-incident; RTO promised without measuring restore throughput at production data size; legal-hold data expired by lifecycle rules.

## Interview follow-ups

**Q: RPO/RTO per tier how?** A: Business impact analysis per data class; tier-0 minutes, tier-2 hours/days; cost follows the tiering, reviewed with product owners.

**Q: Ransomware recovery design?** A: Immutable isolated vaults, separate credentials, retention beyond dwell time, clean-room restore environment, detection-to-restore playbook rehearsed.

**Q: Backup vs replica for DR?** A: Replicas for availability/RTO, backups for corruption/deletion/ransomware — replication faithfully copies mistakes, backups let you go back in time.

**Q: Restore validation?** A: Automated drills with application checks, checksum/count reconciliation, timed reporting; failed drill is a sev-level finding.

**Q: Cost control?** A: Lifecycle tiers, incremental/deduplicated backups, retention by tier, archive for compliance copies; model restore egress too.

## Cheat sheet

- RPO/RTO per data tier; central policies so coverage is automatic.
- Immutable, isolated, cross-region copies with separate credentials.
- PITR for databases; application-consistent capture.
- Restore drills timed and validated — the only proof that counts.
- Retention must exceed attacker dwell time plus detection time.

## Primary sources


- AWS Documentation, Well-Architected Framework pillars (six pillars): https://docs.aws.amazon.com/wellarchitected/latest/framework/workloads.html
- AWS Documentation, What Is AWS Control Tower? (landing zone, controls, Account Factory): https://docs.aws.amazon.com/controltower/latest/userguide/what-is-control-tower.html
- Google Cloud Documentation, Landing zone design in Google Cloud: https://cloud.google.com/architecture/landing-zones

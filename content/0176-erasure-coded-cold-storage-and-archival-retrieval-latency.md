---
title: Erasure-coded cold storage and archival retrieval latency
group: 8 · Storage & files
order: 176
---
# Erasure-coded cold storage and archival retrieval latency

## Definition
Cold/archival storage tiers (S3 Glacier Flexible Retrieval and Deep Archive, Azure Archive, GCS Archive) store data at a fraction of hot-tier price using high-ratio erasure coding, dense media, and sometimes offline/nearline systems, in exchange for retrieval latency of minutes to 48 hours, per-GB retrieval fees, and minimum storage durations of 90–180 days. Data must be restored to a hot tier (or a temporary copy) before it can be read.

## Intuition
Archive pricing is possible because the provider assumes you will almost never read the data: it can pack fragments densely, power down media, and schedule retrieval work in batches. You are trading time for money at an extreme ratio. The design question is therefore not technical but contractual: which data can wait hours to return, and what event would make you pay retrieval fees on petabytes at once?

## Diagram

```
[Hot tier] --lifecycle--> [Archive: erasure-coded, dense media]
                               |  restore request (minutes-hours)
                               v
                         [Temporary hot copy] --> [Reader]
```

## How it works / Formal theory
Under the hood these tiers use erasure coding with wide stripes (high k, modest m) across many devices/facilities to reach overheads near 1.1–1.3× while keeping durability at 11 nines; some providers historically used tape or optical libraries for the coldest tier. Retrieval is a job, not a read: you issue a restore request specifying tier (expedited: minutes, standard: hours, bulk: up to 48 hours for Deep Archive) and retention days for the temporary restored copy, then read it like a normal object while it lasts. Costs stack:

```
archive_total = capacity x archive_price
              + restored_GB x retrieval_price
              + requests x per_request_price
              + early_deletion_charge if deleted before minimum duration
break-even: months_saved x (hot_price - archive_price) > retrieval_cost
```

Minimum billable object size (128 KB in Glacier tiers) makes archiving tiny objects wasteful; pack small files into tar/zip archives before tiering. Lifecycle policies transition objects by age; restoring does not move the archival copy — the restored copy is temporary and billed at standard rates while it exists. Legal hold/compliance retention (Object Lock) commonly pairs with archive tiers.

## Worked example
Hypothetical: 5 PB of compliance backups retained 7 years, read only during audits touching ~1% yearly. Hot storage at $0.023/GB-month costs about $115,000/month. Deep Archive at a hypothetical $0.00099/GB-month costs about $4,950/month — a 23× reduction, saving roughly $1.3M/year. An audit restoring 50 TB at a hypothetical $0.02/GB bulk retrieval costs $1,000 plus temporary hot storage for the restore window. Even a full 5 PB emergency restore at $0.02/GB is $100,000 and up to 48 hours — the scenario to pre-agree with stakeholders, because if the business actually needs that data in 1 hour, archive was the wrong tier regardless of savings. Packing: backups are already large files, so minimum-object-size overhead is negligible.

Retrieval throughput deserves explicit planning: restoring petabytes is bounded by provider restore rates, network bandwidth into the consuming system, and the temporary hot capacity needed to hold restored copies. A restore plan that assumes infinite parallelism will miss its deadline; staging restores in priority order — most critical datasets first — converts an all-or-nothing wait into progressive recovery.

Lifecycle automation should be gradual and observable: transition a small prefix first, watch retrieval requests and error rates, then widen. A policy mistake that archives an active dataset is recoverable but slow and billed per GB, so guardrails such as minimum age, access-based exclusions, and approval for broad transitions are worth the friction.

## Comparisons & trade-offs

| Tier (S3 example) | Price shape | Retrieval | Min duration | Fits |
|---|---|---|---|---|
| Standard | 1× | Milliseconds | None | Active data |
| Infrequent Access | ~0.55× | Milliseconds | 30 days | Backups, older media |
| Glacier Instant | ~0.17× | Milliseconds | 90 days | Rarely read, must be instant |
| Glacier Flexible | ~0.16× | Minutes–12 h | 90 days | DR, compliance |
| Deep Archive | ~0.04× | 12–48 h | 180 days | Long retention, rare access |

## Failure modes & traps
- Archiving data that a product feature or incident process needs within the hour.
- Bill shock from mass retrieval: per-GB fees on petabytes during an unplanned restore.
- Tiny objects archived individually, paying minimum-size and per-request overheads.
- Deleting before minimum duration and paying the remaining months anyway.
- Restore expiry: temporary copy lapses mid-investigation and must be re-restored.
- No tested restore procedure; first archive retrieval happens during a real disaster with unknown throughput limits.

## Interview follow-ups
**Q1: What data belongs in Deep Archive?** Compliance archives, long-retention backups, raw data kept for legal/audit — anything whose retrieval deadline is measured in days.
**Q2: How do you estimate worst-case retrieval cost/time?** Volume × per-GB retrieval price for the chosen speed tier; time from provider SLA for that tier; validate with a partial restore drill.
**Q3: Glacier Instant vs Flexible?** Instant keeps millisecond access at archive-ish prices with retrieval fees; Flexible is cheaper per GB but hours of latency. Choose by access deadline, not price alone.
**Q4: Why pack small files before archiving?** Minimum billable size and per-request fees dominate for tiny objects; archives of many files amortise both.

## Cheat sheet
- Archive = high-ratio EC + dense/offline media; price ~4–17% of hot.
- Retrieval is a restore job: minutes to 48 h, billed per GB.
- Minimum durations 90–180 days; early deletion still billed.
- Minimum billable object ~128 KB; pack small files first.
- Restored copy is temporary and billed at hot rates.
- Drill restores; pre-agree worst-case cost and time with stakeholders.

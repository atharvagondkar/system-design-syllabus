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

## Deep dive — derivations, edge cases and decision rules

Archive economics are a break-even calculation between a small monthly saving and a large contingent retrieval bill. Let $p_h$ and $p_a$ be hot and archive prices per GB-month, $V$ the volume, $q$ the probability-weighted fraction retrieved per month, and $p_r$ the per-GB retrieval price. Archiving wins in expectation when

$$V(p_h - p_a) > q V p_r + C_{requests} + C_{early}$$

so the critical retrieval fraction is $q^* \approx (p_h - p_a)/p_r$. With $p_h = 0.023$, $p_a = 0.001$, and $p_r = 0.02$ dollars, $q^* \approx 1.1$: you could retrieve the entire archive every month and still roughly break even on fees, which shows retrieval fees alone rarely kill the case. The real constraints are latency and the tail event: retrieval time is a queueing problem, since the provider batches restore work and your effective restore bandwidth is whatever share of that batch capacity you are granted, so restoring $V$ bytes takes at least $V / B_{restore}$ where $B_{restore}$ must be measured by drill, not assumed from network speed. Erasure coding underneath sets the floor price: overhead near 1.1–1.3× with wide stripes means the provider stores barely more than your bytes, but reconstruction of a lost fragment reads $k$ fragments, so the provider's internal repair cost is exactly what your retrieval latency subsidises. Minimum-duration charges add an option-like term: archiving data you might delete is selling flexibility, priced at the remaining months.

Hypothetical second example: a media company archives 900 TB of raw camera footage, retained 10 years, with editors retrieving about 2 TB in a typical month for re-cuts. Hot storage at \$0.023/GB-month is about \$20,700/month; Deep Archive at a hypothetical \$0.00099 is about \$890/month, saving roughly \$238,000 a year. Monthly retrieval of 2 TB at \$0.02/GB costs \$40 — noise. The sensitivity that matters is the anniversary documentary scenario: restoring 300 TB within 48 hours costs \$6,000 in retrieval fees, still small, but requires sustained restore throughput of $300\ \mathrm{TB} / 48\ \mathrm{h} \approx 1.7$ GB/s into temporary hot storage that itself costs about \$6,900 for the month it exists. If a drill shows effective restore bandwidth of only 400 MB/s, the same restore takes 8.7 days and the deadline fails regardless of budget. The mitigation is a two-tier archive: keep the 5% of footage most likely to be re-cut in Glacier Instant Retrieval at roughly four times the Deep Archive price — about \$155/month extra — buying millisecond access for the plausible case while the bulk stays deep.

Edge cases: lifecycle transitions are asynchronous and can take days to complete for billions of objects, during which objects bill at the source tier. Restored copies expire on the schedule you set at restore time; an investigation that outlives its restore window pays retrieval again. Objects under legal hold cannot be deleted but can still be transitioned, and some compliance modes forbid tier changes entirely. Retrieval request quotas and per-request fees punish restoring many small objects individually, which is why packing into large archives before tiering is also a retrieval optimisation, not just a storage one. Finally, archive tiers in one region do not protect against region loss unless replicated, and replication of archived objects has its own transition rules.

Decision rules: archive only data whose retrieval deadline exceeds the tier's worst-case restore time by at least 2×, verified by a partial restore drill measuring real bandwidth. Keep expected monthly retrieval fraction under 5% for Deep Archive; above that, Instant Retrieval usually wins once temporary-copy costs are counted. Pack objects to at least several MB before archiving. Never archive data with deletion probability above about 20% inside the minimum duration. Pre-agree the worst-case full-restore cost and duration with stakeholders in writing before the first lifecycle policy ships.

### Sources
- [Amazon S3 storage classes overview](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html)
- [Restoring archived objects in Amazon S3](https://docs.aws.amazon.com/AmazonS3/latest/userguide/restoring-objects.html)## Cheat sheet
- Archive = high-ratio EC + dense/offline media; price ~4–17% of hot.
- Retrieval is a restore job: minutes to 48 h, billed per GB.
- Minimum durations 90–180 days; early deletion still billed.
- Minimum billable object ~128 KB; pack small files first.
- Restored copy is temporary and billed at hot rates.
- Drill restores; pre-agree worst-case cost and time with stakeholders.

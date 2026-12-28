---
title: Multi-region active-passive and failover drills
group: 13 · Architecture patterns
order: 263
---
# Multi-region active-passive and failover drills

## Definition
Multi-region active-passive design runs production in one primary region while one or more standby regions replicate data and wait to take over on failure or planned evacuation. Standby warmth varies: pilot light (core data replicated, minimal compute), warm standby (scaled-down full stack), hot standby (full capacity, near-instant switch). The governing metrics are RTO (recovery time objective — how fast service returns) and RPO (recovery point objective — how much data loss, in time, is acceptable). Failover drills are the practice that makes the design real: untested failover is a plan to improvise during a disaster.

## Intuition
Active-passive trades the data-conflict complexity of active-active for a failover moment: detection, decision, promotion, traffic shift, and the long tail of things that were secretly region-pinned. That moment must be rehearsed until boring, because it will otherwise be performed first under maximum stress with incomplete information. The standby you never fail over to is Schrödinger's infrastructure — simultaneously ready and broken.

## Diagram

```
[Primary region] --async replication--> [Standby region: warm]
        drill: shift 1% -> 100% traffic, measure RTO/RPO, fix gaps
```

## How it works / Formal theory
**Replication and RPO.** Synchronous replication to standby bounds RPO near zero but adds write latency (inter-region RTT) and couples primary availability to the link; asynchronous replication keeps primary fast with RPO equal to replication lag (seconds to minutes). Choose per data tier: payments/ledger may justify synchronous or near-sync; analytics tolerates hours. Backups are a separate layer (point-in-time recovery for corruption/logical errors that replication faithfully copies).

**Failover mechanics.** Detection (health signals distinguishing region failure from monitoring failure), decision (automated versus human-declared — automation is faster but false failover/split-brain is catastrophic; many orgs automate traffic shift for stateless tiers and require human declaration for data promotion), promotion (standby database becomes primary, fencing old primary to prevent dual writes), traffic shift (DNS TTL, global LB weights, anycast), and validation (smoke tests, error/latency watch). Failback is its own project: re-replicate, reconcile writes made in the new primary, schedule return or stay.

**Warmth economics.** Pilot light: cheapest, RTO hours (scale up compute, restore config). Warm standby: RTO tens of minutes. Hot: RTO minutes, near-double cost. Match warmth to RTO commitment and revenue-at-risk per hour; also account for quota/capacity availability in the standby region during a widespread event — reserved capacity or multi-AZ spread within standby matters.

**Drills.** Game days that actually shift production traffic (gradually: 1% → 100% evacuation), measure RTO/RPO against objectives, and fix findings: missing secrets/config in standby, quota limits, DNS TTLs too long, runbooks referencing primary-only tooling, certificates, third-party allowlists (payment provider IP allowlists pointing at primary egress). Drill cadence quarterly for critical systems; every drill that finds nothing was not ambitious enough.

## Worked example
Hypothetical: a SaaS platform, primary region eu-west, warm standby eu-central with async DB replication (lag p95 4 s → RPO ~seconds), standby compute at 25% scale autoscaling on failover. Objectives: RTO 30 minutes, RPO 1 minute. Quarterly drill: declare failover at 10:00, promote DB 10:06, shift DNS/LB weights 10:10 (TTL pre-lowered to 60 s), standby autoscaled by 10:18, smoke tests green 10:22 — RTO 22 minutes inside objective. Findings: payment provider allowlist lacked standby egress IPs (fixed via provider API automation), two cron jobs double-ran post-failover (added leader-election lock), config drift in one service (GitOps reconciliation enforced). Cost: standby ≈ 30% of primary spend versus ~100% for hot/active-active — the saving that funds the drill programme. Failback executed the following weekend as a planned migration, not an emergency.

## Comparisons & trade-offs
| Standby type | RTO typical | RPO driver | Relative cost | Fits |
|---|---|---|---|---|
| Backup/restore only | Hours–days | Backup interval | Lowest | Non-critical, tolerant RTO |
| Pilot light | 1–4 hours | Replication lag | Low | Cost-sensitive, moderate RTO |
| Warm standby | 15–60 min | Replication lag | ~25–50% | Most production SaaS |
| Hot standby | Minutes | Near-zero if sync | ~100% | Strict RTO, revenue-critical |
| Active-active | No failover moment | Lag/conflict model | >100% + complexity | Global latency/availability needs |

## Failure modes & traps
- **Untested failover** discovered broken during the actual region event.
- **Replication lag unmonitored**, RPO silently degrading from seconds to hours.
- **DNS TTLs of hours** pinning users to the dead region after traffic shift.
- **Split-brain**: old primary still accepting writes after promotion; fencing is mandatory.
- **Standby config/secret/quota drift** — the standby that cannot actually run production.
- **No failback plan**, leaving the business permanently on the standby with no replication back.
- **Backups confused with DR**: replication copies corruption; PITR backups cover logical disasters.

## Interview follow-ups
**Q: RTO and RPO — how do they drive design?** A: RPO selects replication (sync for near-zero, async for seconds/minutes); RTO selects standby warmth and automation. Both derive from revenue/regulatory impact per hour and data-loss tolerance, not engineering preference.

**Q: Automated or manual failover declaration?** A: Automate stateless traffic shifting; require human declaration for data promotion where false failover risks split-brain — unless detection confidence and fencing are proven by drills.

**Q: How do you prevent split-brain?** A: Fencing: old primary demoted/read-only or network-isolated before promotion completes, single-writer enforcement, and epoch/term numbers so stale primaries reject writes.

**Q: What do drills actually test?** A: The whole chain under production traffic: detection, promotion, DNS/LB shift, autoscaling, quotas, secrets, third-party allowlists, runbooks, and measured RTO/RPO versus objectives.

**Q: Active-passive or active-active?** A: Active-passive when failover RTO of minutes is acceptable and data consistency matters; active-active when region loss must be a non-event or global latency demands local writes — accepting conflict complexity.

## Deep dive — derivations, edge cases and decision rules

**RTO/RPO as sums and integrals.** Recovery time is a sum of serial phases — detection, decision, promotion, traffic shift, and warm-up — so $RTO=\sum_i t_i$, and the largest term dominates; automating promotion while DNS TTL contributes 30 minutes barely moves the total. Recovery point is an integral of replication shortfall: if write rate is $\lambda(t)$ and replication keeps up except during lag episodes, data loss in transactions is roughly $\int \lambda(t)\,dt$ over the lag window at failure, so RPO in seconds converts to lost writes through current write rate, which is why RPO objectives should be stated with peak write rates in mind. Standby warmth trades money against the warm-up term: pilot light pays little but includes provisioning time in RTO, while hot standby prepays capacity to remove it. Expected annual loss framing helps choose: if region failure probability per year is $p$ and downtime cost per hour is $H$, expected loss is $p \times RTO \times H$, to compare against standby annual cost.

$$RTO=\sum_i t_i \qquad \text{lost writes}\approx\lambda_{\text{peak}}\times RPO$$

Drills measure the $t_i$ empirically; undrilled phases should be assumed to take their worst plausible values, not their design values.

**Second example (hypothetical).** A payments platform writes 2,000 transactions per second at peak, with asynchronous replication lag p95 of 3 seconds, so a region loss at peak risks about 6,000 transactions in flight, which must be reconciled with the payment provider rather than simply declared lost. Its RTO budget is 20 minutes: detection 2, decision 3, promotion 4, DNS shift 5 with a 60-second TTL and client caching, warm-up 6. Sensitivity check: if write rate doubles to 4,000 per second, the same 3-second RPO doubles exposure to about 12,000 transactions, strengthening the case for synchronous replication on the ledger tier; if DNS TTL had been left at 30 minutes, traffic shift alone could exceed the entire RTO budget regardless of promotion speed. Halving warm-up by keeping standby at 50% scale instead of 25% cuts RTO to about 17 minutes, at roughly double the standby compute bill.

**Edge cases beyond the usual list.** Failover during a deploy leaves standby running a different schema version than the data it promotes. Third-party webhook senders keep delivering to the old region's endpoints, duplicating or losing notifications. Scheduled jobs and leader-elected cron tasks can double-run when both regions believe they are primary. Quotas in the standby region, such as instance or IP limits, may be far lower than production because nobody requested increases there. Secrets rotation may have updated primary credentials that standby copies do not yet hold. Client SDKs with hard-coded regional endpoints ignore DNS shifts entirely. Failback can be harder than failover because the new primary has diverged data and the old region's storage must be resynchronised without downtime.

**Decision rules.** If one RTO phase dominates the sum, then fix that phase first because optimising minor phases does not move recovery time. If $\lambda_{\text{peak}}\times RPO$ exceeds what reconciliation can absorb, then move that data tier to synchronous replication because seconds of lag become thousands of records. If false failover would cause split-brain, then require human declaration for data promotion because a wrong failover can be worse than the outage. If standby quotas and allowlists are not continuously verified, then assume failover will stall there because drift accumulates silently. If drills never shift real traffic, then treat RTO as a hypothesis because only production load exposes warm-up and cache effects. If downtime cost per hour times expected RTO is below hot-standby cost, then choose warm or pilot light because resilience spending should follow expected loss.

### Sources
- [AWS Whitepaper: Disaster Recovery Options in the Cloud](https://docs.aws.amazon.com/whitepapers/latest/disaster-recovery-workloads-on-aws/disaster-recovery-options-in-the-cloud.html)
- [Google SRE Book: Testing for Reliability](https://sre.google/sre-book/testing-reliability/)

## Cheat sheet
- RPO → replication choice (sync ≈ 0, async = lag); RTO → standby warmth (pilot/warm/hot).
- Fence old primary before promotion; DNS TTLs pre-lowered; failback is a planned migration.
- Quarterly production-traffic drills measuring actual RTO/RPO; fix drift, quotas, allowlists.
- Backups/PITR separate from replication — replication faithfully copies corruption.
- Standby cost vs revenue-at-risk per hour decides warmth; untested standby is fiction.

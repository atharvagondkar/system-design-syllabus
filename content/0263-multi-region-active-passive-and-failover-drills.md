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

## Cheat sheet
- RPO → replication choice (sync ≈ 0, async = lag); RTO → standby warmth (pilot/warm/hot).
- Fence old primary before promotion; DNS TTLs pre-lowered; failback is a planned migration.
- Quarterly production-traffic drills measuring actual RTO/RPO; fix drift, quotas, allowlists.
- Backups/PITR separate from replication — replication faithfully copies corruption.
- Standby cost vs revenue-at-risk per hour decides warmth; untested standby is fiction.

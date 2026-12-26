---
title: Resharding and online data migration
group: 5 · Databases
order: 96
---
# Resharding and online data migration

> 5.2 Replication & partitioning · Priority P1
## Definition

Resharding is changing how data maps to shards — adding shards, splitting hot ones, or moving tenants — while the system stays online. Online data migration is the general discipline: copying data from old layout to new, keeping both in sync during the transition, verifying correctness, and cutting traffic over without downtime or data loss. It is where sharding decisions come home to roost: systems that pre-partitioned into virtual buckets or used consistent hashing move a fraction of data; systems that hashed modulo N face moving almost everything.

## Intuition

Renovating a shop while it stays open: you build the new shelving, copy stock across aisle by aisle while customers keep shopping, track every sale made from the old shelves so the new shelves stay accurate, then redirect customers and only then demolish the old layout. The hard parts are never the copying — they are the changes happening during the copy, proving the copy is complete, and switching over in a way that can be reversed when something looks wrong at 2 a.m.

## Diagram

```text
Old shards [A][B] --backfill copy--> New shards [A][B][C][D]
Dual-write / CDC stream keeps new shards current during copy
Verify counts/checksums --> cut reads over --> retire old
Online migration: no downtime, rollback path until cutover.
```

## How it works

**Why movement amount depends on scheme.** Hash-modulo-N: going from 10 to 11 shards remaps roughly 10/11 of keys. Consistent hashing: adding a node moves about 1/(N+1) of keys. Virtual buckets (fixed 1,024 buckets assigned to shards): adding shards reassigns whole buckets, moving only the data in reassigned buckets, in controllable units. Range splitting: only the split range moves. This is the concrete payoff of designing for movement before you need it.

**The standard online migration sequence:**

1. **Backfill:** bulk-copy existing data to the new layout, throttled to avoid saturating source/target, resumable and idempotent (upserts keyed by primary key).
2. **Catch-up:** stream changes that occurred during backfill — via CDC from the source log, dual writes from the application, or both — until the target is near-current. CDC is usually safer than dual writes because it captures every writer, including batch jobs someone forgot.
3. **Verify:** row counts, checksums per bucket/range, sampled record comparison, and invariant checks; shadow reads comparing old vs new responses on live traffic without serving them.
4. **Cutover:** flip routing (directory entry, bucket assignment, feature flag) — ideally per bucket/tenant in waves, not big-bang — while keeping the old copy readable for rollback.
5. **Cleanup:** after a bake period, stop syncing and decommission old shards; keep backups until confidence is high.

```
migration state per bucket: COPYING -> CATCHING_UP -> VERIFIED -> CUT_OVER -> DONE
rollback = flip routing back (old copy kept current until bake period ends)
dual-write hazard: write succeeds on old, fails on new (or vice versa)
  -> prefer CDC from one source of truth during transition
```

**Consistency during transition.** Decide the source of truth at each phase. Common pattern: old layout remains authoritative; new layout is a replica built by backfill+CDC; at cutover, briefly pause writes for the migrating bucket (seconds) or use versioned records so late-arriving changes apply in order. Dual writes from application code risk partial failure divergence and miss writers outside the app; if used, pair with reconciliation.

**Throttling and safety.** Copy traffic competes with production: rate-limit backfill, monitor source lag/replication and target compaction, migrate during low-traffic windows where possible, and automate abort criteria (error rate, lag, latency) that pause migration without human intervention.

**Schema and code compatibility.** During migration, old and new code versions coexist; data format changes need expand–contract discipline so both layouts remain readable by both code versions until cutover completes.

## Worked example (hypothetical)

Hypothetical: a SaaS platform outgrows 8 shards; target 24 shards, data 40 TB, pre-partitioned into 1,024 virtual buckets. Adding 16 shards means reassigning about 2/3 of buckets so each shard ends with ~43 buckets; data moved ≈ 27 TB. At a throttled aggregate copy rate of 2 GB/sec (chosen to keep source p99 latency flat), backfill takes ~3.75 hours, run in waves per bucket group. CDC streams changes throughout; per-bucket verification compares counts and rolling checksums; shadow reads run for a day. Cutover flips bucket routing in waves of 64 buckets with automated rollback on error-budget burn. Total elapsed: days, with zero planned downtime and per-wave blast radius. Contrast with hash-modulo-8 and no buckets: nearly all 40 TB moves and routing logic changes globally — same destination, far riskier journey.

## Comparisons & trade-offs

| Approach | Data moved on growth | Downtime | Risk profile |
|---|---|---|---|
| Hash mod N | ~all keys | Often required | Simple start, painful growth |
| Consistent hashing | ~1/(N+1) of keys | None | Ring/vnode management |
| Virtual buckets | Reassigned buckets only | None | Upfront bucket design |
| Range split | Split range only | None | Hot-range management |
| Directory remap | Per-tenant, controlled | None | Directory on critical path |
| Offline dump/restore | Everything | Yes | Simplest, only for small systems |

## Failure modes & traps

- **Dual-write divergence:** partial failures and forgotten writers desynchronise layouts silently; prefer CDC plus reconciliation.
- **Backfill without throttling** saturating source I/O and causing the outage the migration was meant to prevent.
- **Cutover big-bang:** flipping everything at once maximises blast radius; wave by bucket/tenant with rollback.
- **Deleting the old copy too early:** no rollback path when verification missed a class of records.
- **Verification by row count only:** equal counts with different contents pass; use checksums and sampled deep comparison.
- **Forgetting secondary systems:** indexes, caches, analytics pipelines, and backups keyed to the old layout.

## Interview follow-ups

**Q: How do you reshard without downtime?** A: Backfill to the new layout, catch up via CDC, verify with checksums/shadow reads, cut over routing in waves, keep old copy for rollback, then clean up.

**Q: Why virtual buckets or consistent hashing?** A: They bound data movement when shard count changes — buckets reassign wholesale, ring moves ~1/(N+1) of keys — versus near-total remapping with modulo hashing.

**Q: Dual writes vs CDC for catch-up?** A: CDC captures all writers from the source log and avoids partial dual-write divergence; dual writes are simpler to start but need reconciliation to be trustworthy.

**Q: How do you verify a migration?** A: Per-bucket counts plus checksums, sampled record diffs, invariant checks, and shadow-read comparison before serving traffic from the new layout.

**Q: What is the rollback plan?** A: Routing flip back to the old layout, kept current until a bake period passes; never delete the source before rollback is no longer needed.

## Cheat sheet

- Design for movement early: virtual buckets / consistent hashing / directory.
- Sequence: backfill → CDC catch-up → verify → wave cutover → bake → cleanup.
- One source of truth per phase; throttle copies; automate abort criteria.
- Rollback is a routing flip, kept possible until confidence is earned.

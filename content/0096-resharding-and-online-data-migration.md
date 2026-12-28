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

## Deep dive — derivations, edge cases and decision rules

Migration feasibility reduces to two rates: how fast you can copy, and how fast the source changes underneath you. If the dataset is $D$ bytes, copy bandwidth is $B$ bytes/s, and writes generate changes at rate $w$ bytes/s that must also be applied to the target, then a naive copy-then-catch-up converges only if the target's apply rate exceeds $w$; total elapsed time is approximately $D/(B - w)$ when copy and change-apply share the same bottleneck, which diverges as $w \to B$. This is the same queue-stability condition as replication lag, and it dictates throttling: copy rate must leave headroom for production traffic on source I/O, target compaction, and CDC apply, or the migration itself becomes the outage. Movement volume depends on scheme: modulo hashing from $N$ to $N+1$ shards remaps a fraction near $N/(N+1)$ of keys; consistent hashing moves about $1/(N+1)$; virtual buckets move exactly the data in reassigned buckets, so growing from 8 to 24 shards with balanced buckets moves roughly $1 - 8/24 = 67\%$ of data — a large but *controllable* amount, divisible into independent per-bucket units that can pause, resume, and roll back separately.

$$T_{migrate} \approx \frac{D}{B - w}, \qquad \text{fraction moved (buckets)} \approx 1 - \frac{N_{old}}{N_{new}}$$

**Second worked example (hypothetical).** Take a fleet-telematics store, distinct from the SaaS case above, moving one hot tenant of 3 TB from a shared shard to a dedicated shard while it writes 8,000 rows/s of about 1 KB each, i.e. $w \approx 8$ MB/s of change traffic. Copy bandwidth allocated is 300 MB/s, limited to protect source p99 latency. Elapsed backfill is $3 \times 10^6\ \text{MB} / (300 - 8) \approx 10{,}300$ s, about 2.9 hours, during which CDC accumulates and applies roughly $8 \times 10{,}300 \approx 82$ GB of changes — the target must apply CDC at well above 8 MB/s concurrently or catch-up becomes a second phase of similar length. Sensitivity: throttling copy bandwidth to 50 MB/s stretches this to about 19.8 hours, and a 5x write spike ($w = 40$ MB/s) then gives $3\times10^6/(50-40) = 83$ hours — near the divergence cliff. The operational conclusion is to measure $w$ at peak, not average, keep $B \ge 5w$ as a planning floor, and schedule cutover for the tenant's daily trough.

**Edge cases and failure analysis.** Deletes are the classic silent divergence: backfill copies live rows, but a row deleted on the source during backfill may be copied before the delete is streamed, resurrecting it on the target unless CDC ordering or tombstone checks handle it — idempotent upserts keyed by primary key with version/timestamp comparison are the defence. Sequences and auto-increment IDs collide when two layouts generate IDs independently during transition; pre-allocate ID ranges or switch to UUIDs before migrating. Secondary indexes, materialised views, caches, and search indexes keyed to the old layout are routinely forgotten and then serve stale routing after cutover. Schema drift mid-copy breaks naive jobs; expand-contract discipline is a prerequisite. Clock-based "changed since" catch-up misses updates whose timestamps are set by application clocks running behind; log-position-based CDC (LSN/offset) is the reliable cursor. Finally, rollback has an expiry: once the new layout accepts writes the old layout does not have, flipping routing back loses those writes unless reverse CDC was running, so the bake period needs an explicit decision point after which rollback becomes restore-from-backup.

**Decision rules.** Plan copy bandwidth so $B \ge 5 \times w_{peak}$ and source utilisation stays under roughly 70% during backfill, with automatic pause if source p99 latency or replication lag breaches preset thresholds (for example lag over 30 s). Migrate in units — buckets, tenants, ranges — each small enough to copy in under about an hour, so failure and rollback blast radius stays bounded; never big-bang a whole dataset. Require per-unit verification before cutover: row counts equal, checksum match, and shadow-read diff rate under a stated threshold such as 0.01% over at least one peak-traffic window. Keep the old copy synchronised (reverse CDC or dual-apply) through a bake period covering at least one full business cycle — a week for weekly-pattern workloads — before decommissioning. Prefer CDC over dual-writes whenever more than one writer exists. If $w_{peak}$ approaches achievable $B$, do not start: reduce write amplification, add bandwidth, or split the migration into smaller units first.

### Sources

- [PostgreSQL documentation: Logical Replication](https://www.postgresql.org/docs/current/logical-replication.html)
- [MongoDB Manual: Sharding](https://www.mongodb.com/docs/manual/sharding/)

## Cheat sheet

- Design for movement early: virtual buckets / consistent hashing / directory.
- Sequence: backfill → CDC catch-up → verify → wave cutover → bake → cleanup.
- One source of truth per phase; throttle copies; automate abort criteria.
- Rollback is a routing flip, kept possible until confidence is earned.

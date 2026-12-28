---
title: Offline sync and conflict resolution for mobile
group: 9 · Real-time & geo
order: 185
---
# Offline sync and conflict resolution for mobile

## Definition
Offline sync lets a mobile app read and write local data without connectivity, then reconcile with the server when connection returns: uploading local changes, downloading remote changes, and resolving conflicts where both sides modified the same data. Mechanisms include change logs with versions/vector clocks, last-writer-wins (LWW), operational transformation, CRDTs, and server-authoritative merge rules per data type.

## Intuition
Mobile connectivity is intermittent by default: tunnels, flights, dead zones. An app that blocks on the network feels broken; an app that works offline must answer "what if the server version changed while I edited?" The honest answer depends on data type: a note's text can merge, a bank balance cannot be merged by timestamp, and a shopping cart can union. Sync design is choosing, per entity, who wins and what the user sees.

## Diagram

```
[Mobile app: local DB + outbox] --push ops (client IDs)--> [Server]
        ^                                                    |
        +--------- pull changes since version <--------------+
        conflict: base-version check -> merge / copy / CRDT
```

## How it works / Formal theory
A robust pattern: local database as source of truth for UI; every mutation writes data plus an outbox entry in one local transaction; a sync engine pushes outbox changes with client-generated IDs and base versions, pulls server changes since a sync token/cursor, and applies them. Server assigns monotonic versions per entity (or a global sequence per user) so clients can request deltas:

```
push: POST /sync {changes: [{id, entity, base_version, patch}]}
server: if base_version == current: apply, version++
        else: conflict -> merge rule / return server version for client merge
pull: GET /sync?since=cursor -> changes + new cursor (paginated)
```

Conflict strategies: LWW by timestamp (simple, loses data, clock-skew sensitive — use server receipt or hybrid logical clocks); field-level merge (different fields edited merge cleanly); CRDTs for counters/sets/text (converge without coordination, metadata overhead); operational transformation for collaborative text; manual resolution UI for rare high-value conflicts (documents). Deletes need tombstones retained long enough for all clients to sync, else deleted items resurrect. Attachments sync separately as blobs with their own resumable upload, referenced by metadata once complete.

## Worked example
Hypothetical: a notes app, user edits a note offline on phone while also editing on tablet online. Each edit carries base_version 12. Tablet syncs first: server applies, version 13. Phone reconnects and pushes base_version 12: conflict detected. Field-level merge sees phone changed title, tablet changed body — merged automatically as version 14, both clients converge. If both changed the same paragraph, the app keeps server version as canonical and saves the phone version as a conflict copy, notifying the user — data loss avoided, confusion bounded. Sync efficiency: delta pull since cursor transfers only changed notes; a user returning after a month with 40 changed notes downloads kilobytes, not the whole library. Tombstones for deleted notes are kept 90 days; a device offline longer than that does a full resync.

Sync scheduling respects battery and data plans: batch pushes with debounce, prefer unmetered connections for large attachments, and use platform background-sync APIs rather than polling. A sync engine that drains battery gets uninstalled, however correct its merge logic is; efficiency is part of correctness on mobile.

Testing sync requires adversarial conditions: airplane-mode edits on two devices, clock skew, killed app mid-sync, server errors mid-push, and very old clients syncing against new schemas. Property-based tests that generate random edit sequences and assert convergence catch merge bugs that example-based tests miss, because conflict bugs hide in interleavings nobody thought to enumerate.

## Comparisons & trade-offs

| Strategy | Data loss risk | Complexity | Fits |
|---|---|---|---|
| Last-writer-wins | Silent loss | Low | Settings, presence, low-value fields |
| Field-level merge | Low | Medium | Forms, profiles, structured docs |
| CRDTs | None (convergent) | High, metadata | Counters, sets, collaborative data |
| OT | None | High, central server | Real-time text editing |
| Server-wins + conflict copy | None, user resolves | Medium | Documents, notes |
| Manual resolution UI | None | UX cost | Rare, high-value conflicts |

## Failure modes & traps
- Trusting device clocks for LWW; skewed clocks make stale edits win. Use server versions/HLCs.
- Sync cursor advanced before changes are durably applied locally; crash loses updates permanently.
- Tombstones purged too early: long-offline devices resurrect deleted data.
- Whole-entity overwrite instead of patches, clobbering concurrent field edits.
- Outbox not transactional with local writes: change visible in UI but never synced.
- Attachments referenced before upload completes, syncing broken links to other devices.
- No idempotency on push: retried sync duplicates creates.

## Interview follow-ups
**Q1: Design offline sync for a to-do app.** Local DB + outbox, delta sync with cursor, per-item versions, LWW or field merge for titles, CRDT/union semantics for completion state, tombstones for deletes.
**Q2: Two devices edit the same document offline. Resolution?** Detect via base version; merge if disjoint, else conflict copy or CRDT/OT for text; never silent loss for user content.
**Q3: How do you sync efficiently after long offline periods?** Cursor-based deltas with pagination; if cursor too old (tombstones expired), full snapshot resync.
**Q4: What must be idempotent in sync?** Push operations (client IDs), pull application (versions), and attachment uploads; retries are guaranteed.

## Deep dive — derivations, edge cases and decision rules

Conflict probability, not sync bandwidth, is usually the quantity that decides how much merge machinery a product needs. Suppose two devices edit the same entity independently at rates $\lambda_1$ and $\lambda_2$, and one goes offline for duration $\tau$. The chance the online side edits during that window is roughly $1 - e^{-\lambda_2 \tau}$, so conflicts are rare when either edit rate or offline duration is small, and near-certain for a shared document edited daily during a week-long trip. Delta sync cost has a similar closed form: if a user has $E$ entities each changing at rate $\mu$, expected changes over an offline gap $\tau$ are $E\mu\tau$, and sync payload scales with that product rather than with library size — until the cursor ages past tombstone retention, when cost jumps discontinuously to a full snapshot of size $E$:

$$P(\text{conflict}) \approx 1 - e^{-\lambda_2 \tau}, \qquad \text{delta size} \approx E \mu \tau \times \text{patch bytes}$$

Vector clocks make the same point formally: two versions conflict exactly when neither dominates the other component-wise, which is why a single server version number suffices when the server serialises writes, but peer-to-peer sync without a server needs per-replica counters whose size grows with the number of devices that have ever edited. Hybrid logical clocks bound that growth by combining physical time with a counter, preserving causality while staying close to wall-clock order for last-writer-wins tie-breaking.

**Second hypothetical example.** Imagine a field-inspection app where each inspector carries 4,000 asset records, edits 60 per day, and works offline for two-day stretches. Expected delta on reconnect is about 120 changed records; at 2 KB per patch that is roughly 240 KB up, plus a similar pull of office-side changes — trivial even on poor links. Conflict exposure is the real number: if office staff edit any given asset with probability 0.5% per day, then across 120 offline edits the chance at least one collides is about $1 - (0.995)^{240} \approx 70\%$ over the two days, so conflict handling will be exercised constantly even though each individual record is rarely contested. Sensitivity check: if offline duration doubles to four days, delta size doubles to about 480 KB and collision probability climbs toward 91%, while if record count doubles to 8,000 with the same edit rate, delta size barely changes because edits, not inventory, drive payload — but a forced full resync after tombstone expiry would double, which is why retention windows should be sized against the longest realistic offline stretch, not the average.

Edge cases go beyond two editors. A schema migration while devices are offline means old clients push patches in a format the server no longer accepts; versioned patch formats with server-side upconversion beat rejecting sync outright. Partial sync failure — push succeeds, pull crashes mid-apply — must leave the cursor unadvanced, or the client believes it has changes it never stored. Deleting an entity that another device is actively editing offline produces a delete-versus-edit conflict where resurrection may actually be the safer product choice. Attachment-heavy records invert the usual economics: metadata deltas are tiny but a single re-uploaded photo dwarfs a month of patches, so content-addressed blob deduplication matters more than patch compression. Account switching on a shared device must partition local databases per user, or one user's offline outbox syncs into another's account.

Decision rules: if $P(\text{conflict})$ is tiny and data is low-value, then last-writer-wins with server timestamps is enough, because merge machinery would cost more than the losses it prevents. If conflicts are frequent but fields are independent, then use field-level merge, because most collisions dissolve without user involvement. If users edit the same text concurrently, then adopt a CRDT or OT library, because hand-rolled text merge loses data in interleavings tests rarely cover. If offline stretches can exceed tombstone retention, then budget for snapshot resync and make it resumable, because the cost discontinuity will otherwise strand exactly the users who need sync most.

### Sources
- [Apache CouchDB replication protocol](https://docs.couchdb.org/en/stable/replication/protocol.html)
- [Apache CouchDB replication and conflict model](https://docs.couchdb.org/en/stable/replication/conflicts.html)

## Cheat sheet
- Local DB + transactional outbox; sync engine pushes/pulls deltas by cursor.
- Base versions detect conflicts; merge rule chosen per data type.
- LWW loses data and trusts clocks — use server versions/HLCs.
- Tombstones retained longer than max offline period.
- Attachments sync as blobs, referenced when complete.
- Idempotent push/pull; cursor advances only after durable apply.

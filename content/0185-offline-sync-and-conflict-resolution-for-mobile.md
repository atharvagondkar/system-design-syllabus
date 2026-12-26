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

## Cheat sheet
- Local DB + transactional outbox; sync engine pushes/pulls deltas by cursor.
- Base versions detect conflicts; merge rule chosen per data type.
- LWW loses data and trusts clocks — use server versions/HLCs.
- Tombstones retained longer than max offline period.
- Attachments sync as blobs, referenced when complete.
- Idempotent push/pull; cursor advances only after durable apply.

---
title: CRDTs: counters, sets, LWW registers
group: 6 · Distributed systems theory
order: 122
---
# CRDTs: counters, sets, LWW registers

> 6.1 Consistency & CAP · Priority P2

## Definition

A Conflict-free Replicated Data Type (CRDT) is a data structure replicated across nodes that accept updates independently — including during partitions — and are mathematically guaranteed to converge to the same state once updates are exchanged, with no coordination and no conflict resolution step. The guarantee comes from merge operations that are commutative, associative and idempotent: applying updates in any order, any number of times, yields the same result. State-based CRDTs (CvRDTs) merge whole states via a join operation on a semilattice; operation-based CRDTs (CmRDTs) broadcast operations that commute.

## Intuition

Instead of deciding which of two concurrent writes "won", a CRDT designs the data type so both writes can be kept and combined. A counter is not one number but a per-replica tally: my increments live in my slot, yours in yours, and the total is the sum — merging takes the maximum of each slot, so no increment is ever lost or double-counted. The design move is always the same: replace overwriting with accumulating evidence, and define merge as taking the union/maximum of evidence.

## Diagram

```text
Replica A: counter +3 ----merge----> Replica B: counter +5
Merged state: +8 on both, no coordination, order of merges irrelevant
CRDT: merge is commutative/associative/idempotent by construction
Types: G/PN-counter, OR-set, LWW-register (clock-dependent, lossy)
```

## How it works / Formal theory

Canonical types: **G-Counter** (grow-only, per-replica slots, merge = element-wise max, value = sum); **PN-Counter** (two G-Counters, increments minus decrements); **G-Set** (add-only, merge = union); **OR-Set** (observed-remove: each add carries a unique tag, remove deletes only tags it has seen, so a concurrent add survives a remove — "add wins"); **LWW-Register** (value plus timestamp, merge keeps later timestamp — convergent but lossy); **RGA/sequence CRDTs** for collaborative text, where each character has a unique ID and position is derived from causal ordering.

```
G-Counter merge:  M[i] = max(A[i], B[i]) for each replica i; value = sum(M)
OR-Set remove(x): delete tags of x observed locally; concurrent add(x, new tag) survives
Convergence condition: merge commutative + associative + idempotent (join-semilattice)
```

Costs are metadata and tombstones: OR-Set tags and removed elements must be retained until all replicas acknowledge them (causal stability), otherwise a delayed add resurrects deleted data. LWW registers converge trivially but silently discard concurrent writes and depend on clock quality — the weakest CRDT, often a sign the type was not really redesigned. Riak's data types, Redis Enterprise active-active, Automerge and Yjs are production examples.

## Worked example (hypothetical)

Hypothetical: a like counter replicated in three regions as a PN-Counter. Region A records 1,200 increments in its slot, B records 900, C records 300, plus 50 decrements (unlikes) in B's decrement counter. During a partition each region keeps accepting likes locally at ~2 ms instead of paying cross-region coordination. After healing, merge takes element-wise maxima: total = (1,200+900+300) − 50 = 2,350, exactly correct, no likes lost. Contrast a single integer with last-write-wins: whichever region's value wins discards the other regions' increments — potentially 1,200 lost likes. Metadata cost is six counters; the real cost appears in set/text types where tombstones accumulate until garbage collection is safe.

## Comparisons & trade-offs

| Type | Concurrent updates | Metadata | Loses data? | Fits |
| --- | --- | --- | --- | --- |
| G/PN-Counter | All kept | O(replicas) | No | Likes, inventory deltas (with care) |
| OR-Set | Add wins over remove | Tags + tombstones | No | Carts, membership, tags |
| LWW-Register | One wins by timestamp | O(1) | Yes, silently | Low-value profile fields |
| RGA text | Interleaved deterministically | Per-character IDs | No | Collaborative editing |
| Consensus (Raft) | Serialised, one order | Log | No | Invariants, balances, locks |

## Failure modes & traps

- CRDTs guarantee convergence, not invariants: a PN-Counter inventory can go negative when two regions sell the last item. Invariants need coordination or escrow/reservation designs.
- Unbounded tombstone/tag growth when garbage collection waits for causal stability that a long-partitioned replica delays.
- Choosing LWW and calling it conflict-free; convergence is achieved by discarding writes.
- Assuming operation-based CRDTs work over unreliable broadcast; they need causal, exactly-once delivery or idempotent operations.
- Metadata blow-up when every end-user device is a replica identity rather than a small server set.

## Interview follow-ups

**Q: CRDT vs consensus — when each?** A: CRDTs when updates commute and availability matters (counters, sets, text); consensus when a global invariant or single order must hold (balances, uniqueness, locks).

**Q: How does an OR-Set handle remove-then-readd?** A: Readd creates a fresh tag, so the element is present; the old remove only killed previously observed tags.

**Q: Why is LWW dangerous with clock skew?** A: A fast clock wins every conflict, including against genuinely later writes, and the loss is silent.

**Q: State-based vs operation-based?** A: State-based ships whole states (simple, bandwidth-heavy, works over any transport); operation-based ships small operations but needs reliable causal delivery.

**Q: Can a CRDT enforce "username unique"?** A: Not alone — uniqueness is a global invariant; use consensus/unique constraint for claiming, CRDTs for the profile data around it.

Production CRDT adoption is strongest where offline-first or multi-region active-active writes are core requirements: collaborative editors (Automerge, Yjs), active-active databases (Redis Enterprise, Riak data types), and mobile sync layers. The operational questions to ask are how metadata is compacted, what happens after a replica is offline for weeks, and which invariants the application still enforces elsewhere. A CRDT design review that cannot state its tombstone garbage-collection rule and its invariant boundary is incomplete, however elegant the merge functions look.

## Cheat sheet

- Convergence from commutative, associative, idempotent merge (join-semilattice).
- G-Counter: per-replica slots, max-merge, sum. OR-Set: tags, add-wins.
- LWW converges by losing writes; clock skew makes it worse.
- Tombstones/metadata need causal-stability garbage collection.
- Convergence ≠ invariants: negative inventory and duplicate usernames remain possible.

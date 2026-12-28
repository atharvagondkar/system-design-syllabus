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

## Deep dive — derivations, edge cases and decision rules

### Convergence as a lattice join

A state-based CRDT is a join-semilattice: a set of states with a partial order $\sqsubseteq$ ("has seen no more than") and a merge operator $\sqcup$ returning the least upper bound. Convergence follows from three algebraic properties alone. Commutativity, $x \sqcup y = y \sqcup x$, makes merge order irrelevant; associativity makes grouping irrelevant; idempotence, $x \sqcup x = x$, makes duplicate delivery harmless. Because merge only ever moves a replica upward in the lattice, and every update also moves it upward, two replicas that have exchanged all updates must sit at the same least upper bound — there is no other candidate. For a G-Counter with per-replica slots, the order is component-wise: $A \sqsubseteq B$ iff $A[i] \le B[i]$ for every replica $i$, and the join is component-wise maximum. The value $\sum_i M[i]$ is then monotone, which is precisely the property a grow-only counter needs and precisely what a PN-Counter sacrifices by subtracting a second monotone counter.

$$
M = A \sqcup B, \qquad M[i] = \max(A[i], B[i]), \qquad \text{value}(M) = \sum_i M[i], \qquad x \sqcup y = y \sqcup x,\;\; x \sqcup x = x
$$

The OR-Set shows the same pattern with tags: each add of element $x$ creates a unique tag, the state is a set of (element, tag) pairs plus tombstoned tags, and merge is set union. Remove deletes only tags the remover had observed, so a concurrent add carries a tag the remove never saw and survives.

### Second worked example (hypothetical): cart OR-Set under partition

Hypothetical: a shopping cart is an OR-Set replicated between a phone, a tablet, and a server. The cart holds items $\{a, b\}$ with tags $a_1, b_1$. The phone goes offline; on the phone the user removes $b$ (tombstoning $b_1$) and adds $c$ (tag $c_1$). Simultaneously, on the tablet, the user removes $a$ (tombstoning $a_1$) and re-adds $b$ after noticing it, creating tag $b_2$. Neither side sees the other's edits. On reconnection, union merge yields live tags $\{b_2, c_1\}$: $a$ is gone because its only tag was tombstoned and no concurrent add existed; $b$ is present because $b_2$ was concurrent with the phone's remove; $c$ is present. Sensitivity: if the tablet had merely kept $b$ without re-adding, $b$ would be absent after merge, since the phone's remove observed $b_1$. If instead the cart used an LWW register per item with the phone's clock 90 seconds fast, the phone's removal of $b$ would beat the tablet's genuinely later re-add, and the item would silently vanish.

### Edge cases and failure analysis

The classic failure is invariant violation despite convergence: two regions each sell the final unit of inventory because a PN-Counter cannot enforce $\text{value} \ge 0$ without coordination; escrow designs pre-allocate decrement rights per replica to restore the bound. Replica identity churn is a second trap: if every phone install mints a new counter slot, a G-Counter accumulates millions of slots, and merge payloads grow linearly in slot count. Tombstone resurrection is third: collecting a tombstone before a long-offline replica returns lets its stale add reappear, because nothing records that the tag was deleted.

### Decision rules

Choose a CRDT when updates commute by design and availability during partition is worth more than invariant enforcement: counters, sets, flags, collaborative text. Reject it, or pair it with escrow/reservation, when a global invariant such as non-negative inventory, unique usernames, or a spending cap must hold at all times. Budget metadata explicitly: if expected lifetime operations exceed roughly 100 times live elements, require a causal-stability garbage-collection mechanism before adopting OR-Set or sequence types. Cap replica identities to a small server set (tens, not millions) for slot-based counters, aggregating device increments at an edge tier. Treat LWW registers as acceptable only when losing a concurrent write is a product decision with a measured loss rate, and require clock-skew monitoring (alert beyond, say, 1 second) wherever LWW decides outcomes.

### Sources

- [CRDT research and implementations hub](https://crdt.tech/)
- [Automerge, a production CRDT library for collaborative documents](https://automerge.org/)## Cheat sheet

- Convergence from commutative, associative, idempotent merge (join-semilattice).
- G-Counter: per-replica slots, max-merge, sum. OR-Set: tags, add-wins.
- LWW converges by losing writes; clock skew makes it worse.
- Tombstones/metadata need causal-stability garbage collection.
- Convergence ≠ invariants: negative inventory and duplicate usernames remain possible.

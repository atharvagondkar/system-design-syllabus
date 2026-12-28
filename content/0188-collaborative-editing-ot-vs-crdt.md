---
title: Collaborative editing: OT vs CRDT
group: 9 · Real-time & geo
order: 188
---
# Collaborative editing: OT vs CRDT

## Definition
Collaborative editing lets multiple users edit one document concurrently with convergence: all replicas end with identical content regardless of operation arrival order. Operational Transformation (OT) transforms concurrent operations against each other so they apply correctly at each replica, typically coordinated by a central server. Conflict-free Replicated Data Types (CRDTs) design data structures whose operations commute by construction, converging without coordination, at the cost of metadata per element.

## Intuition
Two users insert text at the same position simultaneously. Naively applying both inserts in different orders on different screens gives different documents. OT fixes operations in flight: "insert at position 5" becomes "insert at position 6" after accounting for the other insert. CRDTs avoid positions entirely: every character gets a unique, orderable identity, and the document is the sorted set of characters — order of arrival cannot change the final sort.

## Diagram

```
[User A edits] --ops--> [Server / peers] <--ops-- [User B edits]
        OT: transform ops against concurrent ops
        CRDT: merge states/ops, converge without central order
```

## How it works / Formal theory
OT: each operation is defined against a document version; when concurrent operations meet, a transform function adjusts indices (insert/insert, insert/delete, delete/delete cases) satisfying convergence properties (TP1/TP2). Central-server OT (Google Docs model) serialises operations through the server, simplifying transforms to client-vs-server history. CRDT text types (RGA, Yjs's YATA, Automerge) assign each element a unique ID (site ID + counter) and a reference to its predecessor; the sequence is reconstructed by a deterministic traversal. Tombstones mark deletions until garbage collection is safe (all replicas have seen them).

```
OT:   op' = transform(op, concurrent_op)   # adjust positions
CRDT: element = {id: (site, counter), after: predecessor_id, char, deleted?}
      document = deterministic_order(all elements)
metadata: OT ~ operation history; CRDT ~ per-character IDs + tombstones
```

Yjs and Automerge are the common CRDT libraries; they also provide awareness (cursors/presence) as ephemeral state separate from the document. CRDTs extend beyond text: counters, sets, maps, and JSON-like structures (Automerge) for local-first apps with offline editing and peer-to-peer sync. OT remains strong for centralised, server-authoritative editing with rich formatting models. Intention preservation — the merged result matching what users meant — is the subtle criterion beyond mere convergence for both.

## Worked example
Hypothetical: users A and B both edit "HELLO". A inserts "X" after position 2 (HE|X|LLO) while B deletes "E" (position 1) concurrently. OT: B's delete transforms A's insert position from 2 to 1 (one character before it vanished), and A's insert transforms B's delete target appropriately; both replicas converge to "HX LLO" without the E — "HXLLO". CRDT: characters carry IDs; X references predecessor "E"(id) even though E is tombstoned; traversal yields H, X, L, L, O deterministically on every replica. Scale check: a 100k-character document as a CRDT carries per-character metadata often several times the text size before compaction; Yjs encodes efficiently with run-length compression of sequential inserts from one site. Offline edits for a day merge on reconnect in both models, CRDT without server mediation, OT by transforming against server history since the client's version.

Persistence differs too: OT systems store operation logs with periodic snapshots; CRDT systems store encoded document state plus update logs, compacting when updates accumulate. Either way, loading a large document must not replay its entire history, so snapshot/compaction cadence is a first-order design parameter, not an optimisation.

Access control and history features sit above the merge layer: who may edit versus comment, version history with restore, and suggestions/track-changes modes are product structures built on operations or document states. Choosing OT or CRDT does not answer those questions, but it constrains how history is stored and replayed, so requirements there should feed the choice early.

## Comparisons & trade-offs

| Aspect | OT | CRDT |
|---|---|---|
| Coordination | Central server typical | None required; P2P/offline native |
| Convergence proof | Transform properties, error-prone | By construction |
| Metadata | Operation history | Per-element IDs + tombstones |
| Offline/long divergence | Transform against long history | Merge states/operations anytime |
| Rich text/formatting | Mature (Google Docs) | Supported (Yjs/Automerge), evolving |
| Implementation | Hand-rolling is risky | Use Yjs/Automerge libraries |

## Failure modes & traps
- Hand-rolling OT transforms; subtle TP2 violations cause rare divergence that is brutal to debug.
- CRDT tombstones never garbage-collected; documents grow unboundedly with edit history.
- Confusing convergence with intention: merged text can be identical everywhere and still garble meaning.
- Presence/cursors stored in the document CRDT instead of ephemeral awareness state.
- No access control on operations: a malicious client sends operations deleting others' content; server must authorise.
- Undo semantics across users: undo must revert only own operations, requiring operation attribution.

## Interview follow-ups
**Q1: OT or CRDT for a new collaborative editor?** CRDT via Yjs/Automerge for offline/local-first and simpler convergence; OT if central server authority and an existing OT stack dominate.
**Q2: How does offline editing merge in each?** CRDT: exchange operations/state, deterministic merge. OT: client transforms its queued operations against server operations since its base version.
**Q3: Document metadata growth concerns?** Tombstones and per-character IDs; compaction/GC when all replicas acknowledge, snapshots for loading.
**Q4: How do cursors/presence work?** Ephemeral awareness channel keyed by user, not part of document state; positions anchored to element IDs so they move correctly with edits.

## Deep dive — derivations, edge cases and decision rules

Convergence guarantees differ in where the proof burden sits. OT requires transform functions satisfying TP1 — transforming two concurrent operations in either order yields the same document — and, in peer-to-peer settings, TP2 for transforming against already-transformed operations; violating either produces divergence that may appear only under specific interleavings. CRDTs shift the burden to the data type: if merge is commutative, associative, and idempotent, replicas converge regardless of delivery order or duplication, which is why state-based CRDTs can merge whole states while operation-based ones require causal delivery. The metadata cost for a document of $n$ characters is quantifiable: a sequence CRDT storing an ID and predecessor reference per character might spend 16–32 bytes per character before compaction, so a 200,000-character document carries roughly 3–6 MB of structure for 200 KB of text, and run-length encoding of consecutive inserts from one site is what makes this practical rather than theoretical:

$$\text{metadata} \approx n_{\text{chars}} \times (\text{id} + \text{predecessor} + \text{tombstone flag}), \qquad \text{merge} = \text{commutative} \wedge \text{associative} \wedge \text{idempotent}$$

Tombstone growth follows edit history, not document size: a document rewritten ten times retains references to every deleted character until garbage collection confirms all replicas have passed the deletion, so storage scales with total characters ever typed. OT's history has the symmetric problem — transforming a long-offline client's operations against server history costs work proportional to operations missed, so a client returning after a month of heavy editing faces a transform backlog that snapshots and version vectors exist to bound.

**Second hypothetical example.** Suppose a collaborative wiki has documents averaging 30,000 characters, 40 editors per document over its life, and 5,000 active documents. Naive per-character metadata at 24 bytes gives about 720 KB of CRDT structure per document, or 3.6 GB across the corpus before text and indexes; with run-length compaction bringing effective metadata to about 4 bytes per character for typed prose, that falls to roughly 120 KB per document and 600 MB total. Sensitivity check: if average document length doubles to 60,000 characters, uncompacted metadata doubles to 7.2 GB while compacted metadata also doubles but stays near 1.2 GB, so compaction quality, not document size, decides feasibility; if instead editor count per document doubles while length stays fixed, metadata grows less than linearly because inserts still run-length encode, but tombstone retention lengthens because garbage collection must wait for more replicas to acknowledge deletions, trading storage duration rather than peak size.

Edge cases separate convergence from correctness. Two users concurrently moving the same paragraph in a tree-structured document can create cycles in naive CRDT tree implementations, a known hard problem that text algorithms do not solve. Formatting marks anchored to character ranges behave differently when text is inserted at mark boundaries — whether new text inherits bold is a product decision the algorithm must encode explicitly. Undo in a shared document must invert only the undoing user's operations, and redo after remote edits requires transforming the inverse operation, which libraries handle unevenly. Access revocation mid-session raises a fork problem: a revoked editor's offline operations, made while authorised, arrive after revocation and must be rejected without breaking convergence for everyone else. Finally, intention preservation can fail even when convergence holds, as when concurrent inserts interleave character-by-character into gibberish that every replica agrees on.

Decision rules: if offline and peer-to-peer editing are core requirements, then choose a CRDT library, because convergence without a coordinator is its defining property. If a central server already authorises every operation and rich-text fidelity dominates, then OT or server-serialised operations are defensible, because the server collapses the transform problem to one history. If documents are long-lived with heavy deletion, then verify tombstone garbage collection and snapshot loading before committing, because storage grows with history, not content. If the data is structured records rather than prose, then evaluate map and set CRDTs per field, because text algorithms are the wrong tool for form-like data.

### Sources
- [Yjs documentation](https://docs.yjs.dev/)
- [Automerge documentation](https://automerge.org/docs/hello/)

## Cheat sheet
- OT transforms concurrent ops; central server simplifies; Google Docs model.
- CRDT: unique element IDs + deterministic order; converges without coordination.
- Yjs/Automerge are the practical CRDT choices; do not hand-roll OT.
- Tombstones need GC; metadata can exceed text size uncompacted.
- Presence is ephemeral awareness, separate from document.
- Convergence ≠ intention preservation; test merge semantics.

---
title: Trade-off cheat-sheet: consistency choices per feature
group: 16 · Case playbooks & pattern recognition
order: 313
---
# Trade-off cheat-sheet: consistency choices per feature

## Definition
A consistency cheat sheet maps product features to the weakest consistency model that still preserves their invariants, because stronger consistency costs latency, availability, and money. The spectrum runs from linearizability (every operation appears instantaneous in a single global order) through sequential and causal consistency, read-your-writes and monotonic reads (session guarantees), to eventual consistency with conflict resolution. The skill is choosing per feature, not per system: one product legitimately uses linearizable inventory, causal comments, and eventual like-counts simultaneously.

## Intuition
Consistency is a budget spent where users can perceive or lose money from anomalies. Nobody is harmed if a like count is 1,204 versus 1,207 for ten seconds; somebody is harmed if two buyers both purchase the last seat, or a balance goes negative. Ask for each feature: what breaks, who notices, and can it be repaired later? If repair is possible and harm is cosmetic, eventual consistency buys availability and latency cheaply.

## Diagram

```
Linearizable > sequential > causal > session (RYW) > eventual
   strengthen only where the feature's invariant demands it
```

## How it works / Formal theory
Models and their costs. Linearizable reads/writes need coordination (consensus, quorum with R+W>N, or single-leader with synchronous replication) and pay cross-region latency: a quorum spanning continents cannot answer faster than inter-region RTT, 100-300 ms. Causal consistency tracks dependencies with vector clocks or version vectors and needs no global coordination, suiting comments, chat, and collaborative edits. Session guarantees (read-your-writes, monotonic reads) are achievable with sticky routing or version tokens at modest cost. Eventual consistency with last-writer-wins or CRDTs maximises availability and write throughput.

```
quorum: R + W > N  -> read/write sets overlap (with version checks)
PACELC: if Partition, choose Availability or Consistency;
        Else, choose Latency or Consistency
feature test: invariant? money/safety? user-visible anomaly? repairable?
```

Per-feature defaults: payments/ledger/inventory/uniqueness (usernames, seat holds) — strong/linearizable on the contended record, often via single-writer shard or consensus. Auth/session revocation — strong enough that logout and password change take effect promptly; short token TTLs bound the window. Social graph, feeds, notifications — eventual with read-your-writes for the actor. Counters (likes, views) — eventual, approximate, sharded counters. Chat ordering — per-conversation causal/total order, not global. Collaborative documents — causal with OT/CRDT convergence. Search indexes, recommendations, analytics — eventual by construction, freshness bounded by pipeline lag.

Techniques to strengthen only where needed: conditional writes (compare-and-swap), idempotency keys, single-leader per key/shard, fencing tokens for locks, and compensating transactions (sagas) when atomicity across services is impossible.

## Worked example
Hypothetical marketplace checkout: product page views and review counts are eventual (CDN-cached, minutes stale acceptable). Cart contents use read-your-writes so a user never sees their own item vanish. Inventory decrement for the last unit is a conditional atomic update in the primary store — linearizable for that SKU row. Payment authorisation is idempotent with a client key; order confirmation reads its own write. The seller dashboard aggregates are eventual with a stated lag. One system, four consistency levels, each justified by harm analysis; cross-region active-active applies to browsing, while checkout writes route to the SKU's home region, accepting ~80 ms extra latency on the one operation where correctness pays.

## Comparisons & trade-offs
| Feature | Model | Mechanism | Anomaly tolerated |
|---|---|---|---|
| Seat/inventory hold | linearizable | conditional update, single writer | none (no oversell) |
| Account balance | strong per account | ledger + serialisable txn | none |
| Username claim | linearizable | unique constraint / CAS | none |
| Own profile edit | read-your-writes | version token / sticky read | others see it late |
| Comments/chat | causal | vector clocks, per-thread order | cross-thread reordering |
| Like/view counts | eventual | sharded counters, CRDT | approximate totals |
| Feed ranking | eventual | async fan-out/index | stale ordering |
| Search index | eventual | CDC pipeline | new doc appears late |

## Failure modes & traps
Declaring "strong consistency everywhere" without pricing latency and availability under partition — PACELC makes the trade unavoidable. The reverse trap, eventual everywhere, breaks uniqueness and money invariants that cannot be repaired after the fact. Last-writer-wins with wall clocks loses updates under clock skew; use logical versions. Read-your-writes forgotten after a write-then-redirect causes the classic "my post disappeared" bug. Quorum arithmetic quoted without version reconciliation (R+W>N alone does not resolve concurrent writes). Finally, consistency chosen for the database rather than the feature forces one model on operations with opposite needs.

## Interview follow-ups
**Q: Multi-region active-active for checkout?** A: Browse active-active; contended writes single-home per SKU/account, or consensus with latency cost stated; oversell risk decides.
**Q: Is eventual consistency OK for a shopping cart?** A: With read-your-writes and mergeable cart semantics (CRDT-like union with quantities), yes; checkout revalidates price and stock strongly.
**Q: How do you guarantee read-your-writes?** A: Return a version token on write; reads wait/route until replica reaches that version, or read from leader briefly.
**Q: Counter accuracy for billing?** A: Billing is a ledger, not a counter: append-only records, strong per account, aggregates derived.
**Q: CAP in one sentence?** A: Under partition choose availability or consistency; PACELC adds the everyday latency-consistency trade when no partition exists.

## Cheat sheet
- Choose per feature by harm: invariant/money → strong; cosmetic/repairable → eventual.
- Quorum R+W>N plus version checks; cross-region coordination costs 100-300 ms RTT.
- Session guarantees (RYW, monotonic) fix most user-visible anomalies cheaply.
- Causal for comments/chat/docs; CRDT/sharded counters for tallies.
- Conditional writes, idempotency keys, single-writer-per-key strengthen selectively.

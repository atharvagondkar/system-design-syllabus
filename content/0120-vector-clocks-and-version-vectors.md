---
title: Vector clocks and version vectors
group: 6 · Distributed systems theory
order: 120
---
# Vector clocks and version vectors

> 6.1 Consistency & CAP · Priority P1

## Definition

A vector clock gives each process/replica a counter; an event's clock is the vector of counters showing how many events from each participant lie in its causal past. Comparing vectors: if every component of A is ≤ B's (and at least one <), A **happens before** B; if each has some component greater, they are **concurrent** — neither caused the other, so a genuine conflict may exist. A **version vector** applies the same idea per data item, summarising which replica updates a version incorporates.

## Intuition

A single timestamp forces a total order and pretends one of two simultaneous edits won. A vector clock refuses: Alice and Bob editing offline produce incomparable vectors, so the system surfaces both versions for merging instead of silently discarding one. If Bob edited after receiving Alice's version, his vector dominates hers and safely supersedes it. The vector answers "what had I seen when I wrote this?"

## Diagram

```text
Node A: [A:2, B:1]     Node B: [A:1, B:3]     concurrent: neither dominates
Node C: [A:2, B:3]     dominates both: causally later, wins silently
Vector clock per version detects concurrency vs causality.
Cost: size grows with writers; siblings need merge policy.
```

## How it works / Formal theory

Each process increments its own component per event; messages carry the sender's vector; receivers merge by component-wise maximum, then increment their own component.

```
V(a) <= V(b) component-wise, V(a) != V(b)  =>  a happens-before b
Neither <= the other                       =>  concurrent

Replicas A,B,C; item starts [0,0,0]
A writes:            [1,0,0]
B writes unseen:     [0,1,0]   concurrent with A -> siblings/conflict
C merges, writes:    [1,1,1]   dominates both -> resolved
```

Size grows with writer count, so Dynamo-style systems prune to the most recent K entries (accepting occasional false conflicts) and use dotted version vectors or server-ID components with client context. Causal-consistency systems use vectors or dependency lists to delay an update until its causal predecessors arrive.

Vector clocks also underpin causal consistency implementations beyond key-value stores. Collaborative editing systems, distributed version control, and some message queues track causal dependencies so updates apply in an order respecting their origins. The metadata can travel as explicit dependency lists instead of vectors when the writer set is large and open-ended; the trade-off is message size proportional to recent dependencies rather than total writers. Either way, the principle is identical: record what the writer had seen, and let receivers decide dominance, concurrency, or missing predecessors mechanically rather than by trusting clocks.

A subtle failure is vector growth through replica churn: every replacement node that ever writes adds a component unless IDs are reused carefully, and reused IDs without care can make distinct updates look causally related. Production systems bound this with pruning by age or count, dotted version vectors that name individual update events, and compaction once all replicas acknowledge a version. Mentioning the lifecycle of the metadata — creation, pruning, compaction — signals operational understanding beyond the comparison rule.

## Worked example (hypothetical)

Hypothetical: a cart replicated in three regions with a version vector per cart. The user adds shoes via region A: [A:5,B:2,C:1]. Simultaneously their phone, routed to B, adds a hat from the same base: [A:4,B:3,C:1]. Neither dominates — A-component higher in one, B-component higher in the other — so both siblings are kept. The next read merges by union (shoes and hat), writing back a vector dominating both. Last-write-wins by wall clock would silently drop one item: the exact failure Dynamo's cart example motivates. Cost: 3 counters ≈ 24 bytes per version; with 100 writers, ~800 bytes, and pruning becomes necessary.

## Comparisons & trade-offs

| Mechanism | Detects concurrency | Size | Needs synced clocks | Weakness |
| --- | --- | --- | --- | --- |
| Vector clock / version vector | Yes, exactly | O(writers) | No | Growth; pruning false positives |
| Lamport timestamp | No | O(1) | No | Cannot separate cause from coincidence |
| Wall-clock LWW | No | O(1) | Yes, dangerously | Skew silently loses writes |
| Hybrid logical clock | Partially | O(1) | Bounded skew | Concurrent events ordered arbitrarily |

## Failure modes & traps

- Paying for vectors then resolving all conflicts with LWW — metadata cost kept, data loss kept.
- Letting ephemeral clients be vector components; use replica/server IDs or prune.
- Forgetting clients must return the context they read when writing, else descendants look concurrent.
- Treating concurrent as conflicting: writes to different fields may merge cleanly (CRDTs).
- Over-pruning, misclassifying descendants as concurrent and causing sibling storms.

## Interview follow-ups

**Q: Vector clock vs version vector?** A: Same maths; vector clocks timestamp events, version vectors summarise updates in a data version. State which you mean.

**Q: How does Dynamo use them?** A: Versions carry vectors; reads may return siblings, the client merges and writes back a dominating version.

**Q: Can vectors deliver causal consistency?** A: Yes — apply an update only when local state dominates its dependencies; buffer otherwise.

**Q: 10,000 writers?** A: Impractical raw; use dotted version vectors, interval tree clocks, or a small replica component set with client context.

**Q: NTP needed?** A: No — causality comes from message exchange, immune to clock skew.

Testing vector-clock logic deserves property-based tests: generate random event graphs, apply updates in shuffled orders, and assert dominance and concurrency classifications match the causal graph. Edge cases cluster around pruning, ID reuse and client context handling rather than the comparison rule itself. In interviews, mentioning how you would test conflict detection — especially that concurrent writes are never silently dropped — is often more convincing than reciting the merge rule, because it shows the guarantee is treated as a correctness property rather than a data-structure detail.

## Deep dive — derivations, edge cases and decision rules

A version vector $V$ summarises a causal history: component $V[i]$ counts updates from replica $i$ included in this version, so the history is the set $H(V) = \{(i,k) : 1 \le k \le V[i]\}$. Dominance is set inclusion in disguise — $V \le W$ component-wise exactly when $H(V) \subseteq H(W)$ — and concurrency is incomparability: neither history contains the other, so each version includes an update the other lacks. Merge is component-wise maximum because $H(\max(V,W)) = H(V) \cup H(W)$, the smallest history containing both. This derivation shows both the power and the cost: the vector is a compressed representation of a set of updates, compression works only because each replica's updates are numbered contiguously, and the representation size is $O(m)$ in the number of distinct writers $m$ whose updates appear. Pruning an entry $(i, V[i])$ discards the knowledge that those updates were seen, so a later comparison may classify a descendant as concurrent — a false conflict, safe but wasteful — while the dangerous direction, classifying concurrent versions as ordered, cannot result from pruning alone. Dotted version vectors fix a subtler flaw: when two clients write through the same replica without reading each other, plain vectors can make one appear to dominate the other; adding a dot naming the specific write event restores exactness:

$$
V \le W \iff \forall i,\ V[i] \le W[i] \iff H(V) \subseteq H(W), \qquad V \sqcup W = (\max(V[i], W[i]))_i
$$

Comparison is also $O(m)$, taxing bandwidth and CPU.

**Second worked example (hypothetical).** Consider a hypothetical shared-notes product, distinct from the shopping-cart case above: notes replicated across 4 server regions, but edited from many client devices, with the server regions as vector components. Each version vector is 4 counters; encoded compactly with region IDs, about 40 bytes against a note body averaging 2 KB — 2% overhead, negligible. Conflict rate is the real variable: if a note is edited $\mu = 2$ times per hour from different regions and replication lag is 300 ms, the chance two edits are concurrent is roughly $\mu \times L$ per edit, about $2 \times 0.3/3600 \approx 0.017\%$ — siblings are rare and a merge UI is almost never shown. Sensitivity: during a 30-minute regional partition, concurrent edits accumulate deterministically — every note edited on both sides returns siblings on healing, so if 1% of 50,000 active notes were edited in both partitions, 500 notes need merging at once, and the merge path, however rarely exercised normally, must handle a burst without data loss. If instead clients were vector components, a note edited from 200 devices over its life would carry 200 entries, roughly 2 KB of metadata rivalling the body, and comparisons would cost 50 times more — the quantitative reason components should be servers, not clients, with client context carried as the vector the client last read. Pruning is exact here because the writer set is closed.

Edge cases revolve around identity and context handling. If a client writes without returning the causal context it read, its update looks concurrent with everything, manufacturing siblings from ordinary sequential edits — the most common production cause of sibling storms. Replica replacement reusing an ID with a reset counter makes new updates appear older than they are, potentially causing them to be discarded as dominated; IDs must be unique across incarnations or counters must persist. Garbage-collecting tombstones and old versions before all replicas have seen them breaks the history-inclusion logic, resurrecting deleted values. Concurrent writes to disjoint fields need not conflict; CRDTs merge those automatically. Vectors detect concurrency but do not rank concurrent versions; last-write-wins discards that information.

Decision rules: use version vectors when concurrent writes are possible, must not be silently lost, and the component set can be kept small and closed — server replicas, ideally under about 20 components, keeping metadata under roughly 5% of value size. Require clients to echo causal context on every write, and treat missing context as a bug to reject or log, not a default to accept silently. Prune only entries older than the oldest version any replica may still present, and bound sibling counts with alerting: sustained siblings above about 0.1% of reads signal context-handling bugs or partitions, not normal operation. Choose dotted version vectors when multiple clients write through shared replicas, which is most real deployments. If the writer set is large and open (thousands of devices as first-class writers), prefer CRDTs or dependency-list causal consistency over raw vectors. Property-test merge logic over random causal graphs.

### Sources

- [Riak causal context documentation](https://docs.riak.com/riak/kv/2.2.0/learn/concepts/causal-context.html)
- [Riak conflict resolution documentation](https://docs.riak.com/riak/kv/2.1.3/developing/usage/conflict-resolution.html)## Cheat sheet

- Component-wise ≤ ⇒ happens-before; mixed ⇒ concurrent.
- Increment own component; merge = component-wise max.
- Detects true conflicts LWW cannot; size O(writers), prune at scale.
- Client echoes read context on write.

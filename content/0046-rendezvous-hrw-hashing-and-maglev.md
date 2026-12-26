---
title: Rendezvous (HRW) hashing and Maglev
group: 3 · Load balancing & traffic
order: 46
---

# Rendezvous (HRW) hashing and Maglev

## Definition

Rendezvous hashing, also called highest random weight (HRW), assigns a key by computing a hash of (key, node) for every candidate node and choosing the node with the highest score; adding or removing a node only remaps keys for which that node was, or becomes, the winner — about 1/n of keys. Maglev is Google's load-balancing design that precomputes a large permutation table per backend and fills a lookup table of prime size (65,537 entries in the original paper) so that each backend gets an even share, lookups are O(1), and backend changes disrupt only a minimal fraction of flows.

## Intuition

HRW is an election: every node draws a random number seeded by the key, and the highest draw wins the key. A new candidate only wins the keys where its draw beats all incumbents, which is exactly the minimal-disruption property, with no ring to maintain. Maglev is the precomputed seating chart version of the same idea: instead of holding an election per connection, it fills a big table once so that picking a seat by hashing the flow is instant and the chart changes as little as possible when a backend leaves.

## Diagram

```text
HRW: score = hash(key, node) for every node -> highest score wins
     add node: only keys it wins (~1/n) remap; lookup O(n)
Maglev: flow hash mod 65,537 -> table [A B C B A D ...] -> backend
     O(1) lookup; table rebuilt on membership change, minimal disruption
```

## How it works / Formal theory

HRW's costs and benefits are duals. Lookup is O(n) hash computations per key, trivial for tens of backends, painful for thousands of shards at high request rates — optimisations include weighted HRW (score = −ln(u)/weight for capacity weighting), caching assignments, and two-level schemes. In return, HRW needs no vnode tuning, gives near-perfect balance in expectation, supports arbitrary weights naturally, and makes replica selection easy: take the top-R scoring nodes. It is used in Ceph's CRUSH-adjacent designs, some cache routers, and service-discovery based balancers where backend counts are modest.

Maglev's table construction is the interesting algorithm: each backend generates a pseudo-random permutation of table slots from its name hash; backends take turns claiming their next unclaimed slot (round-robin over permutations) until the table fills. This yields near-equal shares and, crucially, when a backend is removed and the table rebuilt, most entries keep their backend — the paper reports disruption close to the theoretical minimum, preserving connection affinity for stateful flows through a fleet of Maglev balancers that all compute identical tables from the same backend list. Table size being prime (65,537) avoids pathological patterns with the permutation strides. Health is handled by removing unhealthy backends from the set and recomputing, with all balancers converging on the same table deterministically.

Choosing between ring, HRW, and Maglev is about scale and update patterns. Rings need vnode management but O(log n) lookup; HRW is simplest and weight-friendly but O(n); Maglev gives O(1) lookup and minimal disruption for connection balancing at the cost of table rebuilds and memory per balancer. All three share the core promise: membership changes move only about 1/n of assignments.

```text
HRW: owner(key) = argmax over nodes of hash(key, node)
weighted HRW score = -ln(uniform_hash) / weight   (pick minimum)
Maglev: table size M = 65,537 (prime); share per backend ≈ M / n entries
```

```text
key k: score(A)=0.31  score(B)=0.87  score(C)=0.55  ──▶ owner B, replicas B then C
Maglev table: [A B C B A D C ...]  flow hash mod 65537 ──▶ backend
```

## Worked example

Hypothetical: a session-affinity tier has 40 backends and 2 million active flows. A backend is drained for deployment. Under HRW or Maglev, about 1/40 = 2.5% of flows — 50,000 — remap, and only those belonging to the drained node need re-establishment; the other 97.5% keep their backend and their TCP connections through the balancer fleet. Under naive mod-n hashing, roughly 97.5% would remap instead, causing a reconnect storm. HRW lookup cost here is 40 hashes per new flow; at 20,000 new flows/s that is 800,000 hashes/s, negligible. If the tier grew to 2,000 backends at the same flow rate, HRW would need 40 million hashes/s per balancer and Maglev's precomputed table or a ring would be the better engineering choice.

## Comparisons & trade-offs

| Scheme | Lookup | Balance | Weights | Disruption on change | Best fit |
|---|---|---|---|---|---|
| Consistent hashing ring | O(log n) | Vnode-dependent | Via vnode count | ~1/n | Storage, large shard counts |
| Rendezvous (HRW) | O(n) | Excellent | Native (weighted HRW) | ~1/n | Tens of backends, replica choice |
| Maglev | O(1) table | Excellent | Via table share | Near-minimal | Connection LB at Google scale |
| Mod-n | O(1) | Good | Awkward | ~all keys | Fixed fleets that never resize |

## Failure modes & traps

- Using HRW with thousands of nodes on a hot path without caching, then discovering hash computation dominates CPU.
- Hashing (node, key) with a weak combiner so scores correlate across keys and balance collapses; use a proper hash of the pair.
- Forgetting that Maglev balancers must share identical backend lists and health views, or the same flow lands on different backends via different balancers.
- Treating minimal disruption as zero disruption: flows on a removed backend still die and clients must reconnect gracefully.
- Ignoring weights when backends differ in capacity, overloading small nodes under any of these schemes.

## Interview follow-ups

**Q: HRW vs consistent hashing — when each?**

HRW when node counts are modest (tens to low hundreds), weights matter, and simplicity wins. Ring when node/shard counts are large and O(log n) lookup or range streaming matters.

**Q: How does weighted HRW work?**

Transform each node's uniform hash u into −ln(u)/weight and pick the minimum; higher-weight nodes win proportionally more keys. This is the exponential-race trick and preserves minimal disruption.

**Q: Why is Maglev's table size prime?**

Permutation generation uses offset and skip derived from hashing the backend name; a prime table size guarantees the skip sequence cycles through all slots and avoids clustering patterns.

**Q: How do replicas work under HRW?**

Rank all nodes by score for the key and take the top R distinct nodes (respecting rack/AZ anti-affinity by filtering or two-level selection). Removal of one replica promotes the next-ranked node.

**Q: What consistency do Maglev balancers need?**

The same backend set and health state, so tables are identical; Google disseminates this via a controller. Transient disagreement causes some flows to remap, which TCP tolerates by reconnecting.

## Cheat sheet

- HRW: argmax hash(key,node); O(n) lookup, native weights, ~1/n remapping.
- Weighted HRW: score = −ln(u)/weight, pick minimum.
- Maglev: precomputed prime-size table (65,537), O(1) lookup, minimal disruption.
- All three beat mod-n on membership change; choose by node count and lookup rate.
- Identical inputs on every balancer/client are required for consistent assignment.

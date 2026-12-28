---
title: Graph databases and traversal queries
group: 5 · Databases
order: 106
---
# Graph databases and traversal queries

> 5.3 Database types & specialised stores · Priority P1
## Definition

A graph database stores entities as nodes and relationships as first-class edges, each with properties, and answers traversal queries — follow edges from a starting node through multiple hops — efficiently via index-free adjacency: each node directly references its neighbours, so hop cost depends on the node's degree, not total graph size. Neo4j is the archetype; Amazon Neptune and TigerGraph occupy managed/distributed niches. Graph stores shine when the questions are about connections: friends-of-friends, shortest paths, recommendation by shared neighbours, fraud rings, dependency impact analysis.

## Intuition

In a relational schema, relationships live in join tables, and a three-hop question — friends of friends of friends who liked this — becomes a three-way self-join whose intermediate results explode combinatorially. In a graph store, relationships are physical pointers: start at the user node, walk edges to friends, their friends, and so on, touching only the neighbourhood you explore. The cost is proportional to the explored subgraph, not the database. The flip side: questions that are not traversals — aggregate sales by region, scan all users by signup date — gain nothing from adjacency pointers and are usually better served by relational/columnar stores.

## Diagram

```text
(User)-[:FOLLOWS]->(User)-[:LIKES]->(Post)-[:TAGGED]->(Topic)
Traversal: start node, walk edges k hops (index-free adjacency)
Great: recommendations, fraud rings, permissions reachability.
Poor: global aggregations, scans; supernodes explode traversals.
```

## How it works

**Model and storage.** Property graph: nodes with labels and properties, directed typed relationships with properties. Index-free adjacency means traversal follows stored references (in Neo4j, relationship records linked per node) without index lookups per hop. Entry points come from indexes on node properties (find user by ID/email), then traversal takes over. Query languages (Cypher, Gremlin) express patterns declaratively:

```
MATCH (u:User {id: $id})-[:FRIEND]->(f)-[:FRIEND]->(fof)
WHERE NOT (u)-[:FRIEND]->(fof) AND fof <> u
RETURN fof, count(DISTINCT f) AS mutuals
ORDER BY mutuals DESC LIMIT 20   -- friend suggestions by mutual count
```

**Traversal cost and supernodes.** Hop cost scales with degree: a celebrity node with 10 million followers makes any traversal through it explode — the graph form of the hot-partition problem. Mitigations: cap/filter expansions, treat supernode relationships separately (store follower lists in a wide-column store, graph for normal-degree edges), bidirectional search for shortest paths, and degree-aware query planning. Path queries need depth limits and cycle handling; unbounded variable-length paths are a denial-of-service against your own database.

**Distribution difficulty.** Graphs resist sharding: edges cross any partition, so traversals become network hops. Most graph databases scale vertically or with read replicas; distributed graph systems partition vertices and accept cross-partition traversal costs, or replicate the graph for analytics (GraphX/Spark, Pregel-style batch processing) separate from online traversal. This is the honest scaling caveat: if the graph is huge and queries are global analytics, batch graph processing beats an online graph DB; if queries are local traversals on a graph that fits a large node (billions of edges is feasible), index-free adjacency wins.

**Consistency and writes.** Neo4j-style stores offer ACID transactions on a single leader with replica reads. Write-heavy edge ingestion (social graph updates) contends on hot nodes; batching and avoiding supernode write amplification matter. Modelling choices — relationship vs node for events (a purchase as node when it has its own properties/relationships), direction conventions, label design — shape query performance as much as indexes do.

**When relational is enough.** One- or two-hop joins on indexed foreign keys are fast in Postgres, and recursive CTEs handle modest hierarchies (org charts, category trees). Reach for a graph store when hop depth is variable, paths themselves are the answer, or join explosion is measured, not imagined. Many systems keep the system of record relational and project a graph view for traversal queries, syncing via CDC.

## Worked example (hypothetical)

Hypothetical: a professional network, 100 million users, average 200 connections each → 10 billion edges (counted once). Friend suggestions need friends-of-friends ranked by mutual connections for one user: traversal touches 200 friends, then their 200 connections each = 40,000 second-hop nodes, aggregating counts — trivial for index-free adjacency, milliseconds to tens of milliseconds. The relational equivalent self-joins a 10-billion-row edges table twice; with indexes on both columns it is feasible but heavier, and three-hop queries degrade sharply. The celebrity problem: a user with 5 million followers appears in countless traversals; suggestion queries must exclude or cap expansion through supernodes, and follower counts are maintained as properties/counters rather than counted by traversal. Shortest-path "how am I connected to X" uses bidirectional BFS meeting in the middle, typically exploring thousands of nodes instead of millions.

## Comparisons & trade-offs

| Approach | Multi-hop traversal | Aggregations/scans | Scaling | Notes |
|---|---|---|---|---|
| Graph DB (Neo4j) | Index-free adjacency, fast | Weak | Vertical + replicas | Paths, recommendations |
| Relational + joins | Explodes with depth | Strong | Sharding possible | 1–2 hops fine |
| Recursive CTE | Moderate hierarchies | Strong | Single node | Org/category trees |
| Wide-column adjacency | App-managed hops | Weak | Horizontal | Huge graphs, simple hops |
| Batch graph (Pregel) | Whole-graph algorithms | PageRank, components | Cluster batch | Offline analytics |

## Failure modes & traps

- **Supernode traversals** exploding through celebrity/high-degree nodes without caps.
- **Unbounded variable-length paths** and missing depth limits causing runaway queries.
- **Graph DB for non-graph queries:** reporting/aggregations that columnar stores do better.
- **Modelling everything as nodes/edges** without thinking about which traversals must be fast.
- **Ignoring distribution limits:** assuming graph sharding behaves like key-value sharding; edges cross partitions.
- **Counting by traversal** (follower counts) instead of maintaining counters.

## Interview follow-ups

**Q: What is index-free adjacency and why does it matter?** A: Nodes directly reference neighbours, so hop cost depends on local degree, not global graph size — multi-hop traversals stay fast as the graph grows.

**Q: When is a graph database the wrong choice?** A: Aggregation/reporting workloads, simple 1–2 hop joins relational handles well, or graphs needing horizontal write sharding with global queries.

**Q: How do you handle supernodes?** A: Cap expansions, exclude high-degree nodes from traversals, store their adjacency separately, and maintain counters instead of counting edges.

**Q: Shortest path at scale?** A: Bidirectional BFS from both ends, degree-aware expansion, depth limits; precompute for frequent pairs if needed.

**Q: How do graph stores scale?** A: Mostly vertical plus read replicas; distributed variants pay cross-partition traversal costs, and whole-graph analytics move to batch processing.

## Deep dive — derivations, edge cases and decision rules

### Mechanism: branching factor is the whole cost model

Traversal cost is governed by effective branching factor $b$ (average matching degree after type/direction filters) and depth $d$: nodes visited grow as $1+b+b^2+\dots+b^d \approx b^d$ for $b>1$. Index-free adjacency makes each step a pointer chase of roughly constant cost, but it cannot change the exponent — only filtering, direction choice, and pruning can. Bidirectional BFS for shortest path replaces $b^d$ with about $2b^{d/2}$, which at $b=50$, $d=6$ is the difference between $1.6\times10^{10}$ and $2.5\times10^5$ visited nodes. Degree distribution matters more than mean degree: in power-law graphs a few supernodes hold most edges, so expected degree of a node reached by following a random edge is $\langle k^2\rangle/\langle k\rangle$, far above $\langle k\rangle$ — traversals are disproportionately likely to wander into supernodes, which is why caps must be degree-aware rather than depth-only. Relational joins pay the same $b^d$ intermediate-result growth, plus index probes per row; the graph advantage is a smaller constant and early pruning, not different asymptotics.

$$
\text{visited}\approx b^{d}\ \text{(one-way)},\qquad \text{visited}_{\text{bidir}}\approx 2\,b^{d/2},\qquad E[k\mid\text{reached by edge}]=\frac{\langle k^2\rangle}{\langle k\rangle}
$$

### Second worked example (hypothetical): payments fraud-ring sensitivity

Hypothetical: a payments graph has 40 million accounts/devices/cards as nodes and 300 million edges (`USED_DEVICE`, `PAID`, `SHARES_PHONE`). Investigating one flagged account, a 3-hop expansion with filtered branching $b\approx 12$ visits about $1+12+144+1{,}728\approx1{,}900$ nodes — instant. Sensitivity is brutal in $b$: if a shared-device edge type connects through a popular VPN exit node or a merchant settlement account with degree 200,000, one hop through it makes the frontier 200,000 and the next hop unusable. The fix is modelling, not hardware: exclude or separately handle nodes above a degree threshold (say 1,000) for shared-infrastructure types, weight edges by rarity (an edge through a device used by 3 accounts is evidence; through one used by 30,000 it is noise), and score candidate ring members by weighted shared-neighbour counts rather than raw reachability. Depth sensitivity cuts the other way: extending to 4 hops at $b=12$ visits $\approx 21{,}000$ nodes and mostly adds legitimate commerce, diluting precision — fraud rings are usually dense within 2–3 hops, so the fourth hop buys false positives. Precomputing connected components nightly in batch identifies known rings, leaving online traversal for investigating new seeds.

### Edge cases and failure analysis

Variable-length path queries without depth bounds or uniqueness constraints revisit nodes exponentially in dense regions and can pin a node for minutes; always bound depth and use relationship-uniqueness semantics deliberately. Write contention concentrates on supernode adjacency lists: appending an edge to a celebrity node serialises against every other writer touching that node. Property-heavy edges (storing full transaction payloads on relationships) bloat traversal because every hop drags properties through cache; keep payloads in the transactional store and edges lean. Graph projections synced from a relational source drift when CDC lags or deletes are missed, producing phantom paths — investigations then chase entities that no longer exist. Finally, global algorithms (PageRank, community detection) run as online traversals are a category error; they belong in batch engines over exported snapshots.

### Decision rules and thresholds

Adopt a graph store when queries need variable depth of 3+ hops, path-as-answer, or measured join explosion — not for fixed 1–2 hop lookups. Cap expansions through nodes with degree above roughly 1,000–10,000 (tune by type) and maintain counters instead of counting adjacency. Bound every variable-length pattern's depth (typically $\le 5$–$6$ online) and use bidirectional search for shortest paths beyond 3 hops. If the graph exceeds one large node's RAM and queries are global, plan batch processing rather than distributed online traversal. Keep edge properties minimal; if an edge needs its own lifecycle, model it as a node.

### Sources

- [Neo4j documentation](https://neo4j.com/docs/)
- [Amazon Neptune](https://aws.amazon.com/neptune/)

## Cheat sheet

- Nodes + edges as first-class data; traversal cost ~ explored neighbourhood.
- Variable-depth paths and connection questions are the sweet spot.
- Supernodes are the hot-partition problem in graph form — cap and special-case.
- Relational for 1–2 hops/aggregations; project graph views via CDC when needed.

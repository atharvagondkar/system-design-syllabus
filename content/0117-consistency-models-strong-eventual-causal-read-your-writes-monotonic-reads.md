---
title: Consistency models: strong, eventual, causal, read-your-writes, monotonic reads
group: 6 · Distributed systems theory
order: 117
---
# Consistency models: strong, eventual, causal, read-your-writes, monotonic reads

> 6.1 Consistency & CAP · Priority P0

## Definition

A consistency model is the contract a replicated store makes about what reads may return relative to writes. **Linearizability**: reads see the latest completed write, real-time order preserved. **Sequential consistency**: all nodes see one common operation order, not necessarily real-time. **Causal consistency**: happens-before-related operations are seen in that order everywhere; concurrent ones may be ordered differently per node. **Read-your-writes** and **monotonic reads** are session guarantees: you see your own writes, and your reads never go backwards. **Eventual consistency**: if writes stop, replicas converge — no bound on when, or on what reads see meanwhile.

## Intuition

Picture replicas gossiping updates. Linearizability demands everyone act as if there were one shared notebook. Causal consistency lets unrelated news arrive in different orders but never a reply before its question. Eventual consistency promises only that gossip eventually arrives. Session guarantees are personal: whatever others see, your own edit never vanishes and time never rewinds for you — removing most user-visible weirdness far more cheaply than full linearizability.

## Diagram

```text
Strong/linearizable > sequential > causal > session guarantees
  (read-your-writes, monotonic reads) > eventual
Client writes x=2, reads elsewhere: model decides if x=1 is legal.
State model per operation/entity, with staleness bound if eventual.
```

## How it works / Formal theory

The models form a lattice: linearizability implies sequential and causal; causal plus session guarantees is a common strong-but-available combination. Costs differ sharply. Linearizability needs per-operation coordination (consensus, quorum intersection, or a leased leader). Causal consistency needs dependency tracking (version vectors or dependency lists) but no coordination, so it survives partitions. Eventual consistency needs anti-entropy plus a conflict rule. Session guarantees need client-carried version tokens or sticky routing.

```
Model              Coordination?  Partition      Mechanism
Linearizable       yes            minority down  Raft/Paxos, R+W>N
Causal             no             available      version vectors, dependencies
Read-your-writes   no (session)   available      version token, wait-for-version
Monotonic reads    no (session)   available      session max-version tracking
Eventual           no             available      gossip, anti-entropy, LWW/CRDT
```

Bounded-staleness variants (e.g. Cosmos DB) cap lag by time or version count, trading availability when replicas fall too far behind.

Two further models appear in vendor documentation and deserve placement on the map. **Bounded staleness** guarantees reads lag writes by at most a time or version bound, which is stronger than eventual and weaker than linearizable; Cosmos DB exposes it directly. **Consistent prefix** guarantees reads never see a later write without its predecessors — the property change-data-capture consumers and read replicas usually need, so a foreign-key row never appears before its parent. Azure Cosmos DB's five levels (strong, bounded staleness, session, consistent prefix, eventual) are a useful interview reference precisely because they show models as a menu with latency and availability prices attached, not a binary strong/weak switch.

Choosing among models is an anomaly-pricing exercise. Enumerate what a stale or reordered read can cause: a cosmetic glitch, a support ticket, a wrong charge, a safety issue. Then pick the weakest model that excludes the unacceptable anomalies, because every step stronger costs latency, availability, or both. Document the choice per data type; "the system is eventually consistent" is almost always false somewhere that matters, usually authentication, billing, or inventory.

## Worked example (hypothetical)

Hypothetical: comments system, 20,000 reads/sec, three regions. Linearizable reads via cross-region quorum add ~70 ms each. Causal consistency instead: a reply carries its parent's version; a replica missing the parent fetches it or delays the reply, so threads never appear orphaned, while unrelated comments may order differently per region — unnoticeable. Add read-your-writes via a session token holding the client's last write version; reads wait 0–50 ms until the local replica catches up. p50 read latency stays ~4 ms, and the two anomalies users report — "my comment disappeared", "reply before question" — are gone.

## Comparisons & trade-offs

| Model | Anomaly allowed | Latency | In partition | Fits |
| --- | --- | --- | --- | --- |
| Linearizable | None | Quorum RTT | Minority down | Balances, locks, inventory |
| Causal | Concurrent reordering | Local + metadata | Available | Feeds, comments, chat |
| Session guarantees | Others' writes stale | Local, rare wait | Available | Profiles, settings, carts |
| Eventual | Any staleness/conflict | Local | Available | Likes, counts, DNS |

## Failure modes & traps

- Calling leader reads "strong consistency" when async replication can lose acknowledged writes on failover.
- Assuming eventual consistency means rare conflicts; hot keys conflict constantly and need a merge rule.
- Implementing read-your-writes with sticky sessions only — reconnecting to another region breaks it without a version token.
- Paying linearizability for invisible anomalies (view counts) while leaving session anomalies on user-facing data.
- Confusing consistency with durability: reading a write that later vanishes was never durable.

## Interview follow-ups

**Q: Is causal consistency possible during a partition?** A: Yes — it tracks dependencies rather than agreeing a total order, so both sides accept writes and merge later.

**Q: Cheap monotonic reads?** A: Session records the highest version seen; route to replicas at least that fresh, or wait/retry.

**Q: When is eventual consistency wrong, not just weak?** A: When a stale read triggers an irreversible act — dispensing inventory, granting access, charging money.

**Q: DynamoDB "strongly consistent read"?** A: Read of an item reflecting all prior successful writes to it, at higher latency/cost; default is eventual. Scope it per item/operation — it is not a multi-item or cross-region guarantee by itself.

**Q: Sequential vs linearizable?** A: Sequential: one common order respecting program order. Linearizable additionally respects real-time order.

Implementation detail worth knowing: session guarantees are usually enforced with a version token or timestamp the client presents on each request, sometimes called a consistency token or session token. The store compares it with the replica's applied version and either waits, redirects to a fresher replica, or returns an error the client retries. Tokens must survive reconnects and device switches to be meaningful, which is why they are often stored server-side per session rather than only in client memory. Expiry also matters: a token older than the replica's retention of version history cannot be honoured precisely and should degrade explicitly, not silently.

## Cheat sheet

- Linearizable > sequential > causal > eventual; session guarantees are orthogonal.
- Causal: no coordination, partition-available, needs dependency metadata.
- Read-your-writes + monotonic reads via version tokens fix most visible anomalies.
- Match the model to anomaly cost per data type.

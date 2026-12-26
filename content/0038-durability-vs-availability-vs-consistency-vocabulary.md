---
title: Durability vs availability vs consistency vocabulary
group: 2 · Fundamentals
order: 38
---
# Durability vs availability vs consistency vocabulary

> 2.2 Performance concepts · Priority P0

## Definition

Three distinct guarantees are routinely conflated. **Durability**: acknowledged data is not lost, despite failures (measured as probability of loss, or RPO). **Availability**: the system responds successfully to requests within a latency bound (measured in nines / error budget). **Consistency**: reads reflect writes according to a stated model — strong/linearisable (reads see the latest completed write), read-your-writes, monotonic reads, or eventual (replicas converge if writes stop).

## Intuition

Each guarantee is bought with different mechanisms and they trade against each other. Durability comes from replication and backups; availability from redundancy and failover; strong consistency from coordination. A system can be highly durable but unavailable (data safe on disk, service down), available but inconsistent (replicas answering with stale data during a partition), or consistent but unavailable (refusing writes to avoid divergence). Precise vocabulary is what lets a design state which combination each operation gets.

## Diagram

```text
Durability:    acked write survives disk/node loss (replication, backup)
Availability:  request succeeds now (redundancy, failover)
Consistency:   read sees latest write (quorum, linearizability)
Choose per operation: payments strict, like-counts eventual.
```

## How it works / Formal theory

CAP theorem frames one slice: during a network partition, a system must choose consistency (reject/queue operations to avoid divergence) or availability (serve possibly stale/divergent data). Outside partitions, the everyday trade is latency vs consistency (PACELC: else, latency vs consistency): synchronous cross-region replication buys consistency/durability with write latency.

Mechanisms per guarantee:

```text
durability:   synchronous replication, WAL/fsync, backups, erasure coding
              RPO = max data-loss window; 11-nines object storage claims
availability: redundancy, auto-failover, load shedding, graceful degradation
              error budget per operation
consistency:  quorum reads/writes (R+W>N), consensus (Raft/Paxos),
              single-leader serialisation, version vectors, CRDTs
```

Quorum arithmetic (N replicas, W write quorum, R read quorum):

```text
R + W > N  -> read quorum intersects write quorum (strong-ish reads)
N=3, W=2, R=2: tolerates 1 failure, consistent reads
N=3, W=1, R=1: fastest, stale reads and loss risk on node failure
W=N: durable/consistent writes, availability dies with any replica
```

Consistency models ladder, strongest to weakest: linearisable > sequential > causal > read-your-writes/monotonic (session guarantees) > eventual. Most product features need session guarantees, not linearisability; payments/inventory invariants need the strong end, usually scoped per account/item rather than globally.

Vocabulary precision in answers: never say "the database is consistent" — say "booking writes are linearisable per event; availability reads are eventually consistent with ≤5 s staleness; acknowledged bookings are durable with RPO 0 via synchronous standby."

## Worked example (hypothetical)

Hypothetical banking-adjacent wallet: balances, transfers, statements, notifications.

- **Transfer**: strong consistency per account (serialisable debit/credit), durability RPO 0 (synchronous replication before acknowledge), availability 99.95% — during partition, reject rather than risk double-spend (CP choice).
- **Balance read**: read-your-writes for the owner; replica reads with session token; staleness for other viewers not applicable.
- **Statement/history**: eventual, seconds of lag acceptable, availability 99.99% via replicas.
- **Notifications**: at-least-once delivery, duplicates acceptable with dedup IDs, durability via queue retention.

```text
transfer:  CP - consistency+durability over availability
history:   AP - availability over freshness
one system, three guarantee profiles, chosen per operation
```

Numbers attached: synchronous standby in another AZ adds ~1–3 ms write latency; cross-region synchronous would add 70–150 ms, so region failure accepts RPO of seconds (async) or write unavailability — stated as an explicit business decision.

## Comparisons & trade-offs

| Guarantee | Mechanism | Cost | Failure if absent |
|---|---|---|---|
| Durability | Sync replication, backups | Write latency, storage | Acknowledged data lost |
| Availability | Redundancy, failover, shedding | Headroom, complexity | Downtime, error budget burn |
| Strong consistency | Quorums, consensus, single leader | Latency, partition unavailability | Stale reads, invariant violations |
| Eventual consistency | Async replication, anti-entropy | Conflict handling | Temporary divergence |

## Failure modes & traps

- **Conflating durability with availability**: backups exist, service still down for hours.
- **"Eventually consistent" as a shrug**: no staleness bound, no conflict policy, no session guarantees.
- **Global strong consistency demand**: coordination everywhere, latency and availability destroyed; scope per entity.
- **CAP misuse**: invoking CAP for non-partition scenarios; PACELC latency trade is the daily one.
- **Acknowledging before durable**: write acked from memory, crash loses it; fsync/replication before ack for RPO 0.

## Interview follow-ups

**Q: Can a system be durable but unavailable?**
A: Yes — data intact on replicated storage while the service tier is down; restore/failover time is availability loss, not data loss.

**Q: Quorum N=5, W=3, R=3 properties?**
A: R+W>N gives intersecting quorums; tolerates 2 failures for reads and writes.

**Q: Where is eventual consistency unacceptable?**
A: Invariants: balances, inventory, unique usernames, seat booking — scope strong consistency there.

**Q: Read-your-writes implementation?**
A: Route author reads to primary, or session token with version check on replicas, or write-through cache.

**Q: Durability of object storage "11 nines"?**
A: Probability model over erasure-coded fragments across devices/AZs; distinct from availability nines.

## Deeper mechanics

Real systems also expose these guarantees through APIs, and the exposure design matters. Consistency tokens let clients request read-your-writes or bounded staleness explicitly; session guarantees are usually the right default for user-facing reads. Durability acknowledgements should be honest: a write acknowledged before replication must not be described as durable, and clients performing financial operations need to know which acknowledgement level they received. Availability behaviour under overload — fast rejection with retry guidance versus queueing — is part of the contract too. Testing these guarantees requires fault injection: kill replicas during writes and verify no acknowledged data vanished, partition the network and observe which side serves traffic, restore backups and measure actual RPO and RTO. Interviewers reward candidates who describe verification, because guarantees that are never tested degrade silently as systems evolve. The vocabulary, the per-operation profile, and the test story together form a complete answer: what is promised, where, and how anyone knows the promise holds.

## Cheat sheet

- Durability = data not lost (RPO); availability = responds (nines); consistency = reads reflect writes (model).
- CAP: partition forces consistency vs availability; PACELC adds latency trade.
- Quorums: R+W>N for consistent reads; W=N kills write availability.
- Choose guarantee profile per operation, scoped per entity.
- State staleness bounds and conflict policy for eventual paths.

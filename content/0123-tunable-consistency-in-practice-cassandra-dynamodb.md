---
title: Tunable consistency in practice (Cassandra/DynamoDB)
group: 6 · Distributed systems theory
order: 123
---
# Tunable consistency in practice (Cassandra/DynamoDB)

> 6.1 Consistency & CAP · Priority P1

## Definition

Tunable consistency means a replicated store exposes consistency as a per-operation choice rather than a fixed system property. In Cassandra, each read/write carries a consistency level (ONE, QUORUM, ALL, LOCAL_QUORUM, EACH_QUORUM, and others) setting how many replicas must respond. In DynamoDB, reads choose eventual or strongly consistent, writes are acknowledged after replication to a quorum internally, and transactions add ACID semantics at extra cost. The same cluster can serve a latency-critical feed read at ONE and a checkout read at QUORUM.

## Intuition

Different data in one product has different staleness prices, and even the same data has different prices at different moments: browsing a price can tolerate seconds of staleness, charging that price cannot. Tunable consistency lets the application spend latency and availability only where the anomaly would hurt. The catch is that the knob is per operation, so correctness becomes an application-wide discipline: one careless ONE read in the checkout path silently downgrades the whole flow.

## Diagram

```text
N=3 replicas per region
Read LOCAL_ONE:  fast, may be stale        (browse, counts)
Write/read QUORUM (2+2>3): intersects      (cart, profile)
ALL: strongest, any replica down = unavailable
Cassandra levels / DynamoDB strong read: choose per operation.
```

## How it works / Formal theory

With replication factor N=3, QUORUM = 2. Strong consistency for a read-modify-write needs R + W > N, e.g. write QUORUM + read QUORUM. Cassandra levels map to R or W directly; LOCAL_QUORUM restricts the quorum to the local datacentre (low latency, remote regions converge async), EACH_QUORUM requires a quorum in every datacentre (strong globally, availability coupled to all regions). Lightweight transactions (Paxos-based compare-and-set, `IF NOT EXISTS`) provide linearizable single-partition operations at roughly 4 round trips. DynamoDB strongly consistent reads go to the leader replica; eventual reads may hit any replica, typically within a second. TTLs, read repair and hinted handoff operate underneath regardless of level.

```
N=3: ONE+ONE   -> fastest, stale reads, conflicts possible
     QUORUM write + QUORUM read -> R+W=4>3, sees latest completed write
     ALL write + ONE read      -> fast reads, write fails if any replica down
     LOCAL_QUORUM              -> strong within DC, eventual across DCs
```

Latency follows the slowest awaited replica, so QUORUM in one datacentre costs single-digit ms, while EACH_QUORUM across continents costs the inter-region RTT (~70–150 ms) and fails when any region is partitioned.

## Worked example (hypothetical)

Hypothetical: an e-commerce catalogue on Cassandra, N=3 per region, two regions. Product page reads (30,000/sec) use LOCAL_ONE: p50 2 ms, occasional price staleness under a second, acceptable for browsing. Cart writes use LOCAL_QUORUM so a user's own updates are reliably visible to their next LOCAL_QUORUM read. Checkout (300/sec) re-reads price and stock at LOCAL_QUORUM and decrements stock with a lightweight transaction to prevent overselling the last unit. If the second region partitions away, browsing and checkout continue locally (LOCAL levels), while a hypothetical EACH_QUORUM checkout would fail 100% of checkouts during the partition. The design spends strong consistency on 1% of operations where money moves.

## Comparisons & trade-offs

| Setting | Latency | Availability | Guarantee | Use |
| --- | --- | --- | --- | --- |
| ONE / eventual | Lowest | Highest | May be stale, conflicts | Feeds, counts, browsing |
| LOCAL_QUORUM | Low (intra-DC) | Survives remote DC loss | Strong within DC | Carts, sessions, checkout in-region |
| QUORUM (global) | Medium | Majority of all replicas | R+W>N if paired | Single-DC strong ops |
| EACH_QUORUM / ALL | Highest | Fails if any DC/replica down | Strongest, fragile | Rare; compliance writes |
| LWT / transactions | ~4 round trips | Quorum + contention-sensitive | Linearizable CAS | Uniqueness, stock decrement |

## Failure modes & traps

- Writing at ONE and reading at QUORUM expecting strength: R+W = 3, not > 3, so the read can miss the write. Both sides must be counted.
- Using EACH_QUORUM casually and coupling global availability to the weakest region.
- Forgetting lightweight transactions contend: hot partitions serialise through Paxos and throughput collapses.
- Assuming DynamoDB strongly consistent reads are free: they cost double the read capacity units of eventual reads.
- Letting defaults rule: driver default consistency is a design decision whether you made it or not.

## Interview follow-ups

**Q: Write QUORUM, read ONE — what guarantee?** A: Weak: the single read replica may be the one that missed the write. Strength needs R+W>N across the pair.

**Q: LOCAL_QUORUM vs QUORUM in multi-DC Cassandra?** A: LOCAL_QUORUM intersects only within the local DC (fast, partition-tolerant); QUORUM counts replicas globally and may wait on remote replicas.

**Q: When pay for LWTs?** A: Single-partition compare-and-set needs: unique username claim, last-item decrement — low volume, high correctness value.

**Q: DynamoDB equivalent knobs?** A: Eventual vs strongly consistent reads, transactional writes, and global tables' multi-region eventual replication.

**Q: How audit that apps use levels correctly?** A: Log consistency level per query, alert on strong-path operations running at ONE, and test partition behaviour in staging.

Governance is the unglamorous half of tunable consistency: default levels in drivers, code-review rules for strong paths, and metrics showing achieved consistency per operation. Teams also need a written mapping from data type to level — catalogue ONE, cart LOCAL_QUORUM, checkout LWT — so new features inherit deliberate choices instead of copying whichever call site was nearest. Without that mapping, tunable consistency degenerates into accidental consistency, and partition behaviour becomes whatever the least careful query decided.

## Cheat sheet

- Consistency is per operation; R+W>N must hold across the write/read pair.
- N=3: QUORUM=2. LOCAL_QUORUM = strong in-DC, eventual across DCs.
- EACH_QUORUM/ALL couple availability to every region/replica.
- LWT = Paxos CAS, ~4 round trips, contention-sensitive.
- Spend strong consistency where anomalies cost money.

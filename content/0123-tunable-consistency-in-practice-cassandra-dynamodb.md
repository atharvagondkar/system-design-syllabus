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

## Deep dive — derivations, edge cases and decision rules

### Quorum intersection, and what it does not buy

The arithmetic behind tunable consistency is set intersection. With $N$ replicas, a write acknowledged by $W$ and a read contacting $R$ must overlap whenever $R + W > N$, by the pigeonhole principle: two subsets of an $N$-element set whose sizes sum to more than $N$ share at least one element. That shared replica holds a version at least as new as the acknowledged write, so a read that reconciles by timestamp or version can return it. The guarantee is narrower than it first appears in three ways. First, it covers the latest *acknowledged* write; a write still in flight, or acknowledged at a lower level by a different code path, may be missed. Second, intersection guarantees the read *sees* the new version among its responses, not that reconciliation picks it — with last-write-wins and a skewed clock on the older write, the stale value can win the comparison.

$$
R + W > N \;\Rightarrow\; |\text{read set} \cap \text{write set}| \ge R + W - N \ge 1, \qquad P(\text{stale read at ONE}) \approx \frac{N-W}{N}
$$

The stale-read probability at low levels is also derivable. If a write reached $W$ of $N=3$ replicas and a read picks one replica uniformly before anti-entropy or read repair propagates it, the chance of hitting a stale replica is $(N-W)/N$: about 67% after a ONE write, 33% after a QUORUM write.

### Second worked example (hypothetical): sensitivity across levels for a session store

Hypothetical: a session store runs $N=3$ in one region, handling 20,000 reads/sec and 2,000 writes/sec, with replica response times of p50 1 ms, p99 8 ms, and one replica degraded to p99 120 ms during a compaction. At ONE, read latency tracks a single replica: p99 near 8 ms unless the degraded replica is chosen, roughly one read in three. At QUORUM ($R=2$), latency is the second-fastest of three responses, so the degraded replica is almost never awaited and p99 stays near 8–10 ms — quorum reads are *more* tail-resistant than single-replica reads when exactly one replica is slow. At ALL, every read waits for the degraded replica and p99 jumps to about 120 ms. Availability sensitivity inverts the ranking: with each replica independently up 99.9% of the time, ONE succeeds with probability $1-(0.001)^3 \approx 100\%$ if the coordinator can retry across replicas, QUORUM succeeds when at least two are up, about 99.9997%, and ALL succeeds only $0.999^3 \approx 99.7\%$, roughly 26 hours of failed operations per year.

### Edge cases and failure analysis

Hinted handoff and read repair create a subtle edge: a write acknowledged at QUORUM during a replica outage may physically sit on a hint holder, so a subsequent QUORUM read that contacts the recovered replica before hint delivery can still miss it if reconciliation is careless. Clock-based reconciliation is the second failure: Cassandra's last-write-wins uses client or coordinator timestamps, so a writer 5 seconds fast wins conflicts against genuinely later writes for 5 seconds of wall time. Third, lightweight transactions degrade non-linearly under contention: each Paxos round that loses to a concurrent proposer retries, so a hot partition can see throughput collapse by an order of magnitude rather than degrade gracefully.

### Decision rules

Default to LOCAL_QUORUM for both reads and writes in multi-region Cassandra unless a measured latency budget forbids it; it is the cheapest level pair satisfying $R+W>N$ within a region. Permit ONE/eventual only for data whose staleness cost is stated in product terms (browse, counts, recommendations) and never on a path that charges money or grants access. Reserve EACH_QUORUM and ALL for compliance-style writes where failing during a partition is preferable to diverging, and require an explicit availability sign-off, since ALL at 99.9% per-replica uptime caps success near 99.7%. Cap lightweight transactions at low rates per partition — as a rule of thumb, sustained contention above roughly 100 CAS/sec on one key calls for a redesign such as queueing or a counter table. In DynamoDB, budget strongly consistent reads at double the read units and use them only where read-your-write is a correctness requirement, not a comfort.

### Sources

- [Apache Cassandra documentation](https://cassandra.apache.org/doc/latest/)
- [Amazon DynamoDB read consistency documentation](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/HowItWorks.ReadConsistency.html)## Cheat sheet

- Consistency is per operation; R+W>N must hold across the write/read pair.
- N=3: QUORUM=2. LOCAL_QUORUM = strong in-DC, eventual across DCs.
- EACH_QUORUM/ALL couple availability to every region/replica.
- LWT = Paxos CAS, ~4 round trips, contention-sensitive.
- Spend strong consistency where anomalies cost money.

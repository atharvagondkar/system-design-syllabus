---
title: Anti-entropy, read repair and Merkle trees
group: 6 · Distributed systems theory
order: 141
---
# Anti-entropy, read repair and Merkle trees

> 6.2 Consensus & coordination · Priority P1

## Definition

Anti-entropy is the background process by which replicas compare state and repair divergence, ensuring eventual consistency actually converges. **Read repair** fixes stale replicas opportunistically during reads: when a quorum read finds differing versions, the newest is written back to stale replicas. **Merkle trees** make comparison efficient: hashes of data ranges form a tree, so two replicas compare root hashes and descend only into differing branches, locating divergent keys with logarithmic communication instead of exchanging full datasets. Dynamo, Cassandra and Riak use these mechanisms; version control and file sync use Merkle structures similarly.

## Intuition

Replicas diverge constantly — missed writes during downtime, partial quorum writes, hinted handoffs never delivered. Read repair heals hot data quickly because reads touch it, but cold data nobody reads can stay divergent indefinitely, until the one read that matters finds it stale or a replica failure makes the divergence permanent loss. Anti-entropy is the scheduled audit that bounds divergence for all data, and Merkle trees make that audit cheap enough to run continuously.

## Diagram

```text
Replicas diverge (missed writes) --> anti-entropy repair
  Merkle tree compare: hash ranges, sync only differing leaves
  Read repair: quorum read finds stale replica, writes back latest
Scheduled full/incremental repair is not optional in Dynamo-style DBs.
```

## How it works / Formal theory

Merkle tree: leaf hashes over key ranges (or individual keys), parent hash = hash of children, root summarises the dataset. Comparing replicas: exchange roots; if equal, done; if different, compare children recursively until differing leaf ranges are identified, then stream those keys. Cassandra builds Merkle trees per token range during repair; cost is disk I/O to build trees plus streaming of differences.

```
Dataset 1M keys, 100 divergent:
  Full comparison: exchange 1M key hashes (~32 MB at 32 B/hash)
  Merkle tree depth ~20: compare O(divergent x depth) hashes ~ 100 x 20 = 2,000 hashes
Read repair: quorum read returns versions v5, v5, v3 -> return v5, write v5 to stale replica
Hinted handoff + read repair + anti-entropy = layered convergence (fast, opportunistic, complete)
```

Repair scheduling matters: full repair of large datasets is I/O-heavy, so systems use incremental repair (only data changed since last repair, tracked via SSTable marking in Cassandra), sub-range repair, and throttling to protect foreground latency.

## Worked example (hypothetical)

Hypothetical: a Cassandra-like cluster, 10 TB per node, replication factor 3. A node is down for 6 hours receiving no writes; hinted handoff covers the first 3 hours of missed writes (Cassandra's default `max_hint_window_in_ms`; configurable), the rest diverge. Read repair fixes hot keys as traffic touches them, but cold keys remain stale on the rejoined node. Scheduled anti-entropy repair builds Merkle trees over token ranges: root comparison shows most ranges identical; differing ranges stream only the missing mutations — say 40 GB rather than 10 TB. Repair runs throttled over 4 hours to limit foreground impact. Without anti-entropy, a second node failure before cold data is read could reduce some keys to a single stale copy, converting divergence into data loss. Repair cadence must be shorter than the tombstone grace period (default 10 days in Cassandra) or deleted data can resurrect.

## Comparisons & trade-offs

| Mechanism | When it runs | Coverage | Cost | Weakness |
| --- | --- | --- | --- | --- |
| Hinted handoff | Node rejoins (short outages) | Writes during outage window | Stored hints | Window limited; hint holder may die |
| Read repair | During quorum reads | Hot/read data | Extra write on divergence | Cold data never healed |
| Anti-entropy (Merkle) | Scheduled/background | All data | Tree building I/O + streaming | Operationally heavy at scale |
| Full streaming | Node replacement | All data | Full dataset transfer | Slow, network-heavy |

## Failure modes & traps

- Repair interval longer than tombstone grace period: deleted rows resurrect from stale replicas.
- Repair storms: simultaneous full repairs across nodes saturating disk/network and hurting foreground traffic.
- Assuming read repair suffices; cold divergence accumulates silently.
- Merkle tree building over huge datasets without incremental/sub-range strategies.
- Clock-based version comparison during repair resurrecting older writes with newer timestamps.

## Interview follow-ups

**Q: Why Merkle trees instead of exchanging key lists?** A: Logarithmic comparison: identical subtrees are pruned by one hash, so cost scales with divergence, not dataset size.

**Q: Read repair vs anti-entropy?** A: Read repair is opportunistic and covers hot data; anti-entropy is systematic and bounds divergence for cold data.

**Q: Tombstone grace period interaction?** A: Repairs must complete within the grace period or deletions may be forgotten and data resurrects.

**Q: Incremental repair benefit?** A: Only data changed since last repair is processed, cutting I/O dramatically on large datasets.

**Q: How verify convergence?** A: Repair completion metrics, divergence sampling via Merkle root comparison, and stale-read rate monitoring.

Repair operations deserve the same engineering as backups: scheduled, monitored, alerted when overdue, and tested by deliberately diverging a replica and verifying convergence. Modern Cassandra incremental repair and sub-range repair exist because naive full repair at petabyte scale never finishes. Track repair duration, bytes streamed, and time since last successful repair per node as SLOs. An unrepaired cluster is quietly accumulating divergence that converts the next failure from an availability event into a data-loss event, and the conversion is invisible until it happens.

## Deep dive — derivations, edge cases and decision rules

A Merkle tree trades comparison bandwidth against false-positive streaming, and the leaf bucket size is where that trade is set. Suppose a token range holds $K$ keys grouped into buckets of $b$ keys, giving $L = K/b$ leaves and tree depth $d = \lceil \log_2 L \rceil$. If $m$ keys diverge and are scattered uniformly, the expected number of dirty buckets is $L\left(1 - e^{-mb/K}\right)$, which is roughly $m$ when $mb \ll K$ but saturates at $L$ once divergence is dense. Comparison traffic is proportional to dirty buckets times depth, while streamed data is proportional to dirty buckets times $b$, because a bucket whose hash differs is reconciled as a unit even if only one key inside it changed. Total repair cost therefore has two opposing terms:

$$
C(b) \;\approx\; \underbrace{m \log_2\!\left(\frac{K}{b}\right) \cdot h}_{\text{hash exchange}} \;+\; \underbrace{m\, b \cdot s}_{\text{streamed bytes}}
$$

where $h$ is hash size and $s$ is average row size. Differentiating shows the optimum sits where marginal hash savings equal marginal streaming waste; in practice streaming dominates because $s \gg h$, which pushes toward small buckets, until tree-building disk I/O — reading every SSTable to hash it — becomes the binding cost instead. Read repair has a complementary derivation: if a key is read at rate $\lambda$ and each quorum read touches the stale replica with probability $q$, the expected time to heal that key is $1/(\lambda q)$, which diverges as $\lambda \to 0$. That single formula is the whole case for scheduled anti-entropy: healing time for cold keys is unbounded under read repair alone.

Second worked example (hypothetical): a range holds $K = 200$ million keys, average row 800 bytes, and 5,000 keys diverged during a network partition. With $b = 1{,}024$, there are about 195,000 leaves, depth 18, and roughly 5,000 dirty buckets, so hash exchange is near $5{,}000 \times 18 \times 32$ bytes $\approx 2.9$ MB — trivial. But streaming ships whole buckets: $5{,}000 \times 1{,}024 \times 800 \approx 4.1$ GB to move 4 MB of genuinely divergent data, a thousand-fold amplification. Shrinking $b$ to 16 cuts streaming to about 64 MB while hash traffic rises only to roughly $5{,}000 \times 24 \times 32 \approx 3.8$ MB. Sensitivity flips when divergence is clustered rather than scattered: if the 5,000 keys sit in 50 adjacent buckets, large buckets stream almost no waste and small buckets merely add tree-build cost. So bucket size should be tuned to expected divergence geometry — scattered missed writes favour fine leaves; a node that was down for hours, missing a contiguous time slice of every range, does not.

Edge cases are where repair quietly fails. Writes landing during repair mean the two trees are snapshots of different instants, so a root mismatch may reflect in-flight mutations rather than true divergence; incremental repair and repaired-at marking exist to bound this. A tombstone that has been purged on one replica but not another makes hashes differ forever until grace-period rules resolve it, and repairing after `gc_grace_seconds` has elapsed on the purged side resurrects deleted rows. Hash collisions are negligible with 128-bit-plus hashes, but truncated hashes for bandwidth reintroduce a real, if small, false-convergence probability. Finally, comparing trees built over different schema or compaction states produces permanent mismatch noise that masks genuine divergence.

Decision rules: set repair interval below half the tombstone grace period, so one missed or failed cycle still leaves margin — with the common 10-day grace, repair at least every 5 days, and alert when time since last successful repair exceeds 70% of grace. Choose bucket sizes so expected streaming amplification stays under roughly $10\times$ the divergent bytes; if a repair streams more than about 25% of range size, full streaming or node replacement is usually cheaper than Merkle reconciliation. Throttle repair so foreground p99 latency degrades by no more than an agreed budget, commonly 10–20%, and stagger ranges so no two replicas of the same range repair simultaneously. If read-repair writes exceed a few percent of read volume, treat it as a divergence alarm rather than background noise.

### Sources

- [Apache Cassandra documentation](https://cassandra.apache.org/doc/latest/)
- [Dynamo: Amazon's Highly Available Key-value Store (SOSP 2007)](https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf)

## Cheat sheet

- Anti-entropy bounds divergence; read repair heals hot data opportunistically.
- Merkle trees: compare hashes, descend only into differing branches.
- Layered convergence: hinted handoff, read repair, scheduled anti-entropy.
- Repair cadence < tombstone grace period; throttle to protect foreground.

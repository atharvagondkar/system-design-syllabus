---
title: Redis Cluster: hash slots and resharding
group: 4 · Caching
order: 76
---

# Redis Cluster: hash slots and resharding

## Definition

Redis Cluster shards data across nodes using 16,384 hash slots: each key maps to a slot via CRC16(key) mod 16384, and slots are assigned to primary nodes, each optionally with replicas for failover. Clients that are cluster-aware cache the slot-to-node map and route commands directly, following MOVED/ASK redirections when the map changes. Resharding moves slots (and their keys) between nodes online. Hash tags — {tag} inside a key — force related keys into the same slot so multi-key operations and transactions work.

## Intuition

Think of 16,384 numbered pigeonholes distributed among post offices. Every letter's pigeonhole number is computed from its address, so any clerk can route it without a central directory — but the directory of which office holds which pigeonholes must stay consistent, and moving pigeonholes between offices while mail keeps arriving is the operational art. The fixed slot count is the key design choice: slots, not keys, are the unit of assignment and migration, so rebalancing moves slot ranges rather than rehashing the world.

## Diagram

```text
Key --CRC16(key) mod 16384--> hash slot --> primary node (+replicas)
  slots 0-5460: Node A    5461-10922: Node B    10923-16383: Node C
Client caches slot map; MOVED/ASK redirects on resharding.
Hash tags {user:1}: related keys share a slot for multi-key ops.
```

## How it works / Formal theory

Slot maths: 16,384 slots across N primaries gives each about 16384/N slots; with 3 primaries about 5,461 each, with 100 primaries about 164 each. The slot count bounds useful cluster size (beyond a few hundred primaries, slot granularity and gossip overhead dominate; Redis documentation suggests up to ~1,000 nodes). Key distribution quality depends on CRC16 over key names — well-distributed for varied keys, but hash tags deliberately concentrate related keys, and a single hot key still pins to one slot/node regardless of cluster size. Multi-key commands, transactions, and Lua scripts require all keys in one slot, hence hash tags like {user:123}:profile and {user:123}:cart.

Resharding moves slots from source to target: target imports the slot, source migrates keys in batches (MIGRATE), clients receive ASK redirections for keys already moved during transition, and finally the slot assignment flips cluster-wide with MOVED redirections updating client maps. Done well it is online with brief per-key pauses; done carelessly (huge values, hot slots) it causes latency spikes. Adding a node means resharding slots onto it; removing means emptying it first. Failover: replicas monitor primaries via gossip; on failure, a replica is promoted by election among primaries, and clients update slot maps via MOVED errors — brief write unavailability and possible loss of recently acknowledged writes are inherent to asynchronous replication.

Operational constraints: cluster mode requires cluster-aware clients (proxies can hide this), every node must be reachable by clients (NAT/container networking pitfalls with announced IPs), and features like multiple databases (SELECT) are unavailable — only DB 0. Backup, monitoring per node/slot skew, and resharding runbooks are part of running it. Alternatives for scale-out include client-side sharding (consistent hashing in the client/proxy, e.g., mcrouter-style) and managed services hiding cluster mechanics; the slot model itself is the interview-relevant core.

```text
slot = CRC16(key) mod 16384; hash tag: CRC16({tag}) mod 16384
slots per primary ≈ 16384 / N; resharding moves slots, not rehashing keys
multi-key ops require same slot -> use hash tags for related keys
```

```text
Key user:123 ─CRC16 mod 16384─▶ slot 5798 ─▶ primary B (replica B')
Reshard: slot 5798 B ──migrate keys, ASK redirects──▶ primary D, then MOVED
```

## Worked example

Hypothetical: a cache grows from 3 to 6 primaries (each with one replica, 12 nodes total). Each primary initially owns about 5,461 slots holding 60 GB. Resharding moves roughly half the slots — about 30 GB per original primary — to the new nodes. At a throttled migration rate that keeps latency impact negligible, say 50 MB/s per source, the move takes about 10 minutes per primary, parallelisable across sources. During migration, clients see occasional ASK redirects for in-flight keys and update maps on MOVED; application error rate stays near zero if clients handle redirections correctly, which is tested in staging first. Afterwards each primary holds about 30 GB and 2,730 slots, and the cluster has headroom to grow by repeating the process.

## Comparisons & trade-offs

| Aspect | Redis Cluster | Client-side sharding | Single node + replicas |
|---|---|---|---|
| Sharding unit | 16,384 hash slots | Client hash ring | None |
| Client requirement | Cluster-aware (or proxy) | Sharding logic in client/proxy | Simple |
| Resharding | Online slot migration | Manual/ring rebalance | N/A |
| Failover | Replica promotion by election | Depends on setup | Replica promotion (Sentinel) |
| Multi-key ops | Same slot only (hash tags) | Same shard only | Unrestricted |
| Scale ceiling | ~1,000 nodes, slot granularity | Large | One node's RAM/CPU |

## Failure modes & traps

- Non-cluster-aware clients or proxies that mishandle MOVED/ASK, causing error storms during resharding/failover.
- Hash tags overused (everything tagged {global}), collapsing the cluster onto one slot and node.
- Hot keys/slots saturating one primary while cluster averages look healthy; resharding slots does not split a key.
- Announced IP misconfiguration in containers/NAT, so clients are redirected to unreachable node addresses.
- Assuming failover is lossless: asynchronous replication can drop acknowledged writes on promotion.

## Interview follow-ups

**Q: Why 16,384 slots?**

Enough granularity for balancing across hundreds of nodes while keeping slot maps compact (2 KB bitmap per node in gossip). It bounds practical cluster size and migration granularity.

**Q: How do hash tags help and hurt?**

They co-locate related keys for multi-key atomicity, but concentrate load and memory on one slot. Tag by entity (user/order), never globally.

**Q: What happens to clients during resharding?**

ASK redirects for migrating keys, MOVED after slot flip; cluster-aware clients update maps transparently. Test client behaviour before production resharding.

**Q: Cluster vs Sentinel?**

Sentinel gives HA for a single-primary dataset that fits one node; Cluster adds sharding for datasets/throughput beyond one node, with multi-key restrictions.

**Q: How do you add capacity safely?**

Add nodes, reshard slots gradually with throttling, monitor per-node latency/memory skew, verify client redirection handling, and keep replicas balanced across AZs.

## Deep dive — derivations, edge cases and decision rules

The fixed slot count is a compromise between balance granularity and gossip cost. With $S = 16{,}384$ slots shared among $N$ primaries, the finest rebalancing step is one slot, so the best achievable balance has residual imbalance of order $N/S$ of total data; at $N = 100$ primaries each holds about 164 slots and moving one slot shifts roughly 0.6% of a node's data, while at $N = 1{,}000$ each holds about 16 slots and a single slot is over 6% of a node, making fine balance impossible. Slot assignment is also the unit of failure detection and failover: a replica promotes for a whole slot range, so data at risk from asynchronous replication is the write volume of those slots during the replication lag window. Key-to-slot mapping via CRC16 is uniform only if key names are varied; the effective load of a slot is the sum of its keys' popularity, so slot count balance does not guarantee load balance under Zipfian access — a slot containing several hot keys stays hot however evenly slots are counted.

$$\text{slots per primary} \approx \frac{16{,}384}{N}, \qquad \text{rebalance granularity} \approx \frac{N}{16{,}384}, \qquad \text{slot load} = \sum_{k \in slot} \lambda_k$$

Hypothetical second example: a cluster of 9 primaries holds 270 GB, about 30 GB and 1,820 slots each, and one primary runs at 85% CPU while peers sit near 45% because several hot keys hash into its slots. Sensitivity analysis shows why generic resharding disappoints: moving 300 slots away cuts its memory by about 5 GB but, if the hot keys remain, CPU barely moves; the correct move is identifying the specific hot slots and migrating those, or replicating the hot keys themselves. Contrast growth-driven resharding: adding 3 primaries means each existing node sheds about a quarter of its slots, roughly 7.5 GB per node, and at a throttled 40 MB/s migration rate that is about three minutes of key transfer per source, during which ASK redirects add a round trip for migrating keys. If values are large, migration time scales with bytes; if keys are tiny and numerous, per-key MIGRATE overhead dominates and batching matters more than bandwidth.

Edge cases concentrate on clients and topology. A client with a stale slot map after failover receives MOVED errors; well-behaved clients refresh and retry, but retry without backoff during a partition turns redirection into a self-inflicted load spike. Hash tags that embed a low-cardinality field, such as a country code, collapse a large fraction of the keyspace into a few slots, silently defeating sharding while slot counts look balanced. Resharding a slot containing a very large value can block migration and spike latency on both source and target. Minority partitions raise the classic trade-off: a primary cut off from the majority may keep accepting writes until it notices, and those writes are lost when the partition heals and the promoted replica wins. Announced-address misconfiguration in containers makes nodes redirect clients to unreachable IPs, an outage that looks like a cluster failure but is pure configuration.

Decision rules: keep primaries in the range where slots per node stay in the hundreds — roughly 10 to 100 primaries for most workloads — and treat hundreds of primaries as a signal to reconsider key design or use a proxy tier. Monitor load skew per node and per slot, not just slot counts; investigate max-to-mean CPU above about 1.5. Throttle resharding so migration traffic stays a small fraction of node bandwidth, reshard during low-traffic windows, and verify client MOVED/ASK handling in staging before any production move. Use hash tags only at entity granularity, and audit the largest tags by memory and ops. Place replicas in different availability zones from primaries, and state explicitly in design docs that failover may lose the last replication-lag window of acknowledged writes; if that is unacceptable, Redis Cluster is the wrong store for that data.

### Sources

- [Redis documentation](https://redis.io/docs/latest/)
- [Amazon ElastiCache](https://aws.amazon.com/elasticache/)

## Cheat sheet

- 16,384 slots; slot = CRC16(key) mod 16384; slots are the migration unit.
- Hash tags co-locate related keys for multi-key operations — tag by entity.
- Resharding is online with ASK/MOVED redirections; clients must be cluster-aware.
- Failover promotes replicas; async replication can lose recent writes.
- Hot keys still pin to one node; cluster scale does not fix skew.

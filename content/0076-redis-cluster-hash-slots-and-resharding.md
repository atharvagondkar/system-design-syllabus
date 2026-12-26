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

## Cheat sheet

- 16,384 slots; slot = CRC16(key) mod 16384; slots are the migration unit.
- Hash tags co-locate related keys for multi-key operations — tag by entity.
- Resharding is online with ASK/MOVED redirections; clients must be cluster-aware.
- Failover promotes replicas; async replication can lose recent writes.
- Hot keys still pin to one node; cluster scale does not fix skew.

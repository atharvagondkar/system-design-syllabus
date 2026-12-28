---
title: Unique ID generation: UUID, Snowflake, ULID, sequences
group: 5 · Databases
order: 114
---
# Unique ID generation: UUID, Snowflake, ULID, sequences

> 5.3 Database types & specialised stores · Priority P0
## Definition

Unique ID generation assigns identifiers that never collide across records, nodes, and time, while balancing sortability, size, coordination cost, and information leakage. The main families: database sequences/auto-increment (centralised, monotonic, small), UUIDs (128-bit, coordination-free, random or time-ordered variants), Snowflake IDs (64-bit, time-ordered, node-partitioned), and ULIDs/KSUIDs (lexicographically sortable, timestamp-prefixed). The choice affects index locality, sharding, API exposure, and whether IDs themselves leak business information like order volume or creation order.

## Intuition

An ID is a name tag issued under constraints. A central ticket dispenser (sequence) gives neat ascending numbers but everyone must queue at one machine, and the numbers reveal exactly how many tickets were issued. Letting everyone invent random 128-bit names (UUIDv4) needs no queue and collisions are astronomically unlikely, but the names are long and unordered, scattering database index inserts everywhere. Snowflake splits the name tag into fields — timestamp, machine number, local counter — so names sort by creation time, need no central queue, and fit in 64 bits, as long as machines agree on the time and their own numbers.

## Diagram

```text
UUIDv4: random 128-bit, no coordination, poor index locality
UUIDv7/ULID: time-ordered prefix, sortable, still decentralised
Snowflake: 41-bit ms | 10-bit worker | 12-bit seq = 64-bit ordered
Sequence: central, gapless-ish, bottleneck + reveals volume
```

## How it works

**Sequences.** Database sequences/auto-increment: monotonic, compact (8 bytes), perfect index locality (appends at B-tree right edge). Costs: single-node coordination (sharding needs ranges/strides per shard — odd/even allocation, pre-allocated blocks cached by app servers), predictability (enumerable IDs leak volume and invite scraping/IDOR probing), and gaps from rollbacks/caching (normal; sequences guarantee uniqueness, not contiguity).

**UUIDs.** 128-bit. v4 is random (122 random bits): collision probability negligible — birthday bound reaches ~50% only around 2^61 IDs. Costs: 16 bytes (36 as text), random insert pattern fragmenting clustered indexes and hurting cache locality. v1/v6/v7 embed timestamps: UUIDv7 (RFC 9562) puts a 48-bit Unix millisecond timestamp first, then randomness — time-ordered, index-friendly, coordination-free, the modern default recommendation. ULID is similar: 48-bit ms timestamp + 80-bit randomness, Crockford base32, 26 chars, lexicographically sortable.

**Snowflake.** Twitter's 64-bit layout:

```
| 1 bit sign | 41 bits timestamp (ms since epoch) | 10 bits worker | 12 bits sequence |
41 bits ms ≈ 69 years; 10 bits = 1,024 workers; 12 bits = 4,096 IDs/ms/worker
max per worker ≈ 4.1M IDs/sec; roughly time-ordered across workers
```

Requirements: unique worker ID assignment (coordination at startup via ZooKeeper/etcd/config), clock discipline — if a worker's clock moves backwards (NTP correction), it must wait or refuse to issue IDs to avoid duplicates/disorder. IDs are compact, sortable, and shard-friendly; they leak creation time and approximate volume, and worker bits cap fleet size unless layout is customised (Discord, Instagram variants adjust bit allocations).

**Collision and entropy maths.** Random ID safety is birthday-bound: for b random bits, collisions become likely around 2^(b/2) IDs. 64-bit random IDs collide around ~4 billion IDs (2^32) at 50% — too risky at scale; 122-bit UUIDv4 is safe for any realistic count. Short IDs (URL shorteners, 6–8 chars base62 ≈ 36–48 bits) need collision checks/retries or structured allocation, not blind randomness.

**Exposure and security.** Sequential public IDs enable enumeration and volume inference; use unguessable public IDs (UUID/ULID/random token) while keeping internal sequential keys if desired — the dual-ID pattern. IDs are not authorisation: always check ownership regardless of guessability.

## Worked example (hypothetical)

Hypothetical: a messaging system generating 500,000 message IDs/sec across 200 servers, IDs used as primary keys in a sharded store and exposed in APIs. Sequences: central bottleneck and cross-shard coordination — out. UUIDv4: coordination-free but random inserts fragment indexes at this rate and 16-byte keys inflate every index. Snowflake: each server issues locally, 12-bit sequence allows 4,096/ms = 4.1M/sec/worker, far above the 2,500/sec/worker needed; 64-bit, time-ordered for range scans by ID, worker IDs assigned from the deployment system. Clock-backwards handling: if NTP steps a clock back, the generator pauses until time catches up (bounded), alerting if excessive. Public exposure leaks message timing/volume approximately — acceptable here; if not, expose a separate random public ID. Alternative UUIDv7 achieves similar ordering without worker-ID management at 16 bytes — the trade to state explicitly.

## Comparisons & trade-offs

| Scheme | Size | Ordered | Coordination | Index locality | Leaks |
|---|---|---|---|---|---|
| Sequence | 8 B | Strictly | Central/block allocation | Perfect appends | Volume, enumerable |
| UUIDv4 | 16 B | No | None | Random, fragmenting | Nothing |
| UUIDv7 / ULID | 16 B / 26 chars | Time-ordered | None | Good appends | Creation time |
| Snowflake | 8 B | Roughly (per worker exact) | Worker IDs + clocks | Good appends | Time, volume approx |
| Short random (base62) | 6–8 chars | No | Collision check/retry | Random | Little, but enumerable space |

## Failure modes & traps

- **Clock moving backwards** in Snowflake generators issuing duplicate/out-of-order IDs without guards.
- **Worker ID collisions** when two nodes share an ID after redeploy/config error — duplicates at scale.
- **UUIDv4 clustered primary keys** fragmenting B-trees and bloating indexes under heavy inserts.
- **Enumerable public IDs** leaking volume and enabling scraping/IDOR attempts.
- **Assuming sequence contiguity:** gaps from rollbacks/caching are normal; never build logic on gaplessness.
- **64-bit random IDs at billion scale** hitting birthday-bound collisions.
- **Timestamp bits exhaustion** or epoch choices that overflow sooner than the system's life.

## Interview follow-ups

**Q: Snowflake bit layout and limits?** A: 41-bit ms timestamp (~69 years), 10-bit worker (1,024 nodes), 12-bit sequence (4,096/ms/worker); needs worker-ID assignment and clock-backwards protection.

**Q: UUIDv4 vs UUIDv7?** A: v4 random, unordered, index-fragmenting; v7 timestamp-prefixed, time-ordered and index-friendly, both coordination-free 128-bit.

**Q: Why avoid sequences in sharded systems?** A: Central coordination bottleneck and cross-shard allocation complexity; block allocation or Snowflake/UUIDv7 distribute generation.

**Q: Collision risk of random IDs?** A: Birthday bound ~2^(b/2); 122-bit UUIDv4 is negligible-risk, 64-bit random collides around billions, short IDs need checks/retries.

**Q: Should public IDs be sequential?** A: Prefer unguessable public IDs (dual-ID pattern) to prevent enumeration/volume leakage, while still enforcing authorisation on every access.

## Deep dive — derivations, edge cases and decision rules

The governing derivation for random identifiers is the birthday bound. Drawing $n$ IDs uniformly from $2^b$ values, the collision probability is $P \approx 1 - \exp(-n(n-1)/(2 \cdot 2^b))$, so risk becomes material when $n$ approaches $2^{b/2}$, long before the space is exhausted. Inverting gives the design rule: to keep collision probability below $\epsilon$ at volume $n$, need roughly $b \ge 2\log_2 n + \log_2(1/\epsilon)$ random bits. Structured IDs replace probability with accounting: a Snowflake-style layout partitions bits among time, worker, and per-millisecond sequence, so capacity is a product, $2^{b_t}$ milliseconds of lifetime times $2^{b_w}$ workers times $2^{b_s}$ IDs per millisecond per worker, and the binding constraint is whichever field the workload exhausts first. Time-ordered random IDs such as UUIDv7 split the difference: the timestamp prefix gives index locality, while the remaining random bits must still satisfy the birthday bound *within* each millisecond bucket, because IDs minted in the same millisecond share the prefix and collide only through their random suffix:

$$
P_{coll} \approx 1 - \exp\left(-\frac{n(n-1)}{2^{b+1}}\right), \qquad \text{capacity}_{snow} = 2^{b_w} \cdot 2^{b_s} \ \text{IDs/ms}
$$

Index locality has its own arithmetic: appending to the right edge of a B-tree touches one hot leaf page, whereas uniform-random inserts touch a number of distinct leaves proportional to insert count until the tree fits in cache, multiplying page splits, WAL, and cache misses by roughly the ratio of tree size to buffer pool.

**Second worked example (hypothetical).** Consider a hypothetical payments ledger minting IDs on 64 app servers at a peak of 80,000 IDs/s, distinct from the messaging case above, with IDs as primary keys and also printed on customer receipts. UUIDv4 gives $b=122$ random bits; even at $n = 10^{12}$ lifetime IDs, $P_{coll} \approx 10^{24}/2^{123} \approx 10^{-13}$, negligible — but random inserts into a 500 GB clustered index thrash the buffer pool. A custom Snowflake layout with 41-bit milliseconds, 7-bit worker (128 servers, double today's fleet), and 15-bit sequence allows $32{,}768$ IDs/ms/worker, versus the required $80{,}000/64 = 1{,}250$ IDs/s/worker — three orders of magnitude of headroom, meaning sequence bits could be traded for worker bits if the fleet might grow past 128. Sensitivity: if peak grows 100-fold to 8M IDs/s across 512 servers, per-worker demand is 15,625 IDs/s, still trivially inside 15-bit sequence capacity, but worker bits must reach 9, so the layout chosen today determines whether that future is a config change or an ID-format migration. UUIDv7 avoids worker management entirely; its 74 random bits (after timestamp, version, and variant) give per-millisecond collision risk at 80 IDs/ms of about $80^2/2^{75}$, utterly negligible, at the cost of 16-byte keys doubling index entry size versus 8-byte Snowflake. For receipts, neither is ideal: both leak creation time, so a separate random public reference is warranted.

Edge cases are dominated by clocks and identity assignment. A worker whose clock steps backwards must not mint IDs in an already-used millisecond with a reset sequence; correct implementations spin-wait, borrow future milliseconds, or refuse, each with different latency and monotonicity consequences. Virtual-machine snapshot restore and container cloning can resurrect a worker ID with a stale clock, producing duplicates that no amount of sequence width prevents. UUIDv7 generators that use a monotonic counter in the random field improve ordering within a millisecond but must handle counter overflow by waiting for the next millisecond. Sequence-based IDs cached in blocks by application servers create gaps and out-of-order commits, breaking any consumer that treats ID order as commit order. Finally, lexicographic sortability of ULIDs and UUIDv7 holds only if encoding preserves byte order — case-insensitive or locale-aware string collation in some databases silently destroys it.

Decision rules: if IDs are internal primary keys at more than roughly 10,000 inserts/s into a table larger than the buffer pool, require time-ordered IDs (UUIDv7, ULID, or Snowflake) and reject UUIDv4. Choose Snowflake when 8-byte keys matter and worker identity can be assigned reliably at deploy time; choose UUIDv7 when generators are ephemeral, numerous (thousands of clients), or outside your operational control. Size random suffixes from the inverted birthday bound with $\epsilon \le 10^{-9}$ at projected lifetime volume, which means at least about 90 random bits for $10^{12}$ IDs — short codes under 60 bits always need collision detection and retry. Reserve worker bits for at least $4\times$ today's fleet, and alert on clock-backwards events rather than silently absorbing them. Keep public-facing IDs unguessable with at least 80 bits of entropy, separate from internal keys, whenever enumeration would leak volume or enable probing.

### Sources

- [RFC 9562, Universally Unique IDentifiers](https://datatracker.ietf.org/doc/html/rfc9562)
- [PostgreSQL UUID functions documentation](https://www.postgresql.org/docs/current/functions-uuid.html)## Cheat sheet

- Sequence: compact/monotonic, centralised, enumerable. UUIDv7/ULID: ordered, coordination-free, 16 B.
- Snowflake: 41/10/12 bits, 64-bit ordered, needs worker IDs + clock guards.
- Random IDs: birthday bound decides safety; short IDs need collision handling.
- Index locality favours time-ordered IDs; public IDs should be unguessable.

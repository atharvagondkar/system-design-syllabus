---
title: Local (in-process) caching and coherence
group: 4 · Caching
order: 78
---
# Local (in-process) caching and coherence

> 4.2 Cache failure modes & Redis · Priority P1
## Definition

A local (in-process) cache stores data inside the application process itself — in heap memory managed by libraries such as Caffeine or Guava Cache on the JVM, or equivalent structures in Go, Python, or Node — instead of in a shared external service like Redis. Each application instance holds its own copy. That makes reads extremely fast (a hash-map lookup, tens of nanoseconds to a few microseconds, no network hop, no serialisation), but it creates a coherence problem: when data changes, every instance's copy is stale until it expires or is explicitly invalidated, and there is no single place to ask what the current value is.

## Intuition

Think of each server keeping a sticky note on its own monitor. Reading the note is instant, but when the underlying fact changes, someone must walk around updating every monitor — or you accept that notes may be wrong for a while and rewrite them on a timer. A shared cache is the whiteboard in the middle of the room: one place to update, but everyone walks to it for every read. Local caching wins when the data is read constantly, changes rarely, and a few seconds of staleness is harmless — feature flags, configuration, reference data, hot product metadata. It loses when correctness depends on all instances agreeing immediately, such as account balances or inventory counts.

## Diagram

```text
App instance [L1 local cache, TTL seconds] --> Redis (L2) --> DB
  x60 instances: each holds a copy; coherence bounded by L1 TTL
  or pub/sub invalidation on write (missed message = stale till TTL)
Hot config/flags: L1 absorbs almost all reads, near-zero latency.
```

## How it works

**Mechanics.** A local cache is typically a concurrent hash map with a maximum size, an eviction policy (Caffeine uses Window-TinyLFU admission with LRU-ish eviction, giving near-optimal hit rates), optional TTL expiry (`expireAfterWrite`) or refresh-ahead (`refreshAfterWrite`, which serves the stale value while one thread reloads asynchronously), and a loader function invoked on miss. Because values are live objects, there is no serialisation cost — but also a risk: if callers mutate a cached object, they corrupt it for everyone in that process, so cached values should be immutable.

**Sizing bound.** The cache competes with the application for heap. A common guardrail is capping it at a fixed entry count or a fraction of heap (say 5–15%) and watching GC pressure; an unbounded local cache is a slow memory leak that ends in long GC pauses or OOM kills. Per-entry overhead matters: a small object with map overhead can cost several hundred bytes, so 1 million entries is rarely "just the data".

**Coherence strategies**, in increasing strength:

1. **TTL only** — accept staleness bounded by the TTL; simplest and often sufficient.
2. **Pub/sub invalidation** — on write, publish the changed key to a topic (Redis pub/sub, Kafka, SNS); each instance evicts that key. Staleness shrinks to message-delivery time, but a missed message (instance down, reconnect gap) leaves a stale entry until TTL, so keep a TTL as backstop.
3. **Versioned values** — embed a version/timestamp and check it against a cheap shared source on read, trading some of the speed away.
4. **Write-through to shared cache, local as L1** — the classic two-level design: L1 local (very short TTL, e.g. 5–30s), L2 Redis, L3 database. Most reads stop at L1; coherence is bounded by the short L1 TTL.

```
read(key):
  v = L1.get(key)                 # in-process, ~microseconds
  if v: return v
  v = L2.get(key)                 # Redis, ~0.5-1 ms
  if v: L1.put(key, v, ttl=15s); return v
  v = DB.query(key); L2.put(key, v, ttl=300s); L1.put(key, v, ttl=15s)
  return v
```

**Fleet effect.** With N instances, each caches independently, so the database sees up to N fills per key per TTL window, and a popular key occupies memory N times. Cold starts matter too: a freshly deployed instance has an empty cache, so rolling deploys temporarily shift load to L2/database — warm-up or gradual traffic shifting helps.

## Worked example (hypothetical)

Hypothetical: 60 application instances each handle 2,000 requests/sec, and every request needs a feature-flag/config object that changes a few times a day. Without local caching, that is 120,000 Redis reads/sec for identical data. With a local cache at 30-second TTL, each instance reloads at most once per 30s: 60/30 = 2 loads/sec fleet-wide, and read latency drops from ~0.7 ms to negligible. The cost: a flag flip takes up to 30s to reach every instance. If the flag is a kill switch needing faster propagation, add pub/sub invalidation to cut that to under a second typically, keeping the 30s TTL as the safety net for missed messages. State that staleness budget explicitly — it is the real design decision.

## Comparisons & trade-offs

| Dimension | Local cache | Shared cache (Redis) |
|---|---|---|
| Read latency | ns–µs, no network | ~0.3–1 ms same-AZ |
| Coherence | Per-instance, TTL/invalidation lag | Single copy, update once |
| Memory | Duplicated across instances | Stored once (per replica) |
| Capacity | Bounded by app heap | Dedicated, tens of GB+ |
| Failure blast radius | Dies with instance, cold on restart | Shared dependency for all |
| Serialisation | None (live objects) | Required |

## Failure modes & traps

- **Unbounded growth:** no maximum size, so a key-space explosion (e.g. caching per-user data for millions of users) OOMs the process.
- **Mutable cached objects:** one request mutates a cached list and every later request sees the corruption.
- **Stampede within the process:** on expiry of a hot key, hundreds of threads reload simultaneously; use per-key load coalescing (Caffeine's `get(key, loader)` does this) or refresh-ahead.
- **Stale-forever via missed invalidation:** pub/sub without a TTL backstop means one dropped message serves wrong data indefinitely.
- **Caching the wrong tier of data:** per-user, fast-changing, or must-be-consistent data belongs in the shared tier; local caches shine on small, hot, slow-changing reference data.
- **Deploy cold-start surge:** all instances restart, L1s empty, database absorbs full traffic; stagger deploys and keep L2 warm.

## Interview follow-ups

**Q: When is a local cache the right call over Redis?** A: Small, hot, read-mostly data where a bounded staleness window (seconds) is acceptable and the read rate would otherwise swamp a shared cache or add needless latency to every request.

**Q: How do you keep N instances coherent?** A: Bound staleness with a short TTL, optionally broadcast invalidations over pub/sub for near-real-time eviction, and keep the TTL as backstop; if you need strict coherence, do not cache locally.

**Q: How do you size it?** A: Cap entries or heap fraction, estimate per-entry overhead, measure hit rate and eviction rate, and confirm GC pause times stay within budget under peak load.

**Q: What is refresh-ahead and why use it?** A: After a refresh interval, the first reader triggers an asynchronous reload while everyone keeps using the current value, avoiding both expiry stampedes and latency spikes on the reload path.

**Q: Why not cache everything locally and skip Redis?** A: Memory duplication, incoherence, cold starts, and no shared view; large or per-user datasets and anything needing cross-instance consistency still need the shared tier.

## Cheat sheet

- Local = fastest read, weakest coherence; staleness budget is the design knob.
- Always bound size; cached objects immutable; coalesce loads per key.
- Two-level L1 (seconds TTL) + L2 Redis (minutes) + DB is the standard pattern.
- Pub/sub invalidation shrinks staleness; TTL remains the backstop.
- Best for config, flags, reference data; avoid for balances/inventory.

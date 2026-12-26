---
title: Write-through, write-back and write-around
group: 4 · Caching
order: 66
---

# Write-through, write-back and write-around

## Definition

Write-through, write-back (write-behind), and write-around are policies for how writes interact with a cache. Write-through updates cache and database synchronously before acknowledging, keeping cache always fresh at the cost of write latency. Write-back acknowledges after updating cache only, flushing to the database asynchronously, gaining write speed and batching at the risk of data loss if the cache dies before flushing. Write-around writes directly to the database, bypassing cache, so cache is populated only on reads — avoiding pollution by write-once-read-never data.

## Intuition

Three ways to handle updating a reference book. Write-through: update the desk copy and the archive copy before telling anyone it is done — slow, always consistent. Write-back: update the desk copy, tell everyone immediately, and send corrections to the archive in batches later — fast, but if the desk burns down, corrections are lost. Write-around: send the update straight to the archive and leave the desk copy absent or stale until someone actually asks for it — sensible for material nobody may read.

## Diagram

```text
Write-through: App --> Cache --> DB (sync) --> ack   [fresh, slower]
Write-back:    App --> Cache --> ack; flush to DB async [fast, loss risk]
Write-around:  App --> DB; cache filled on read miss   [cold cache]
Pick per data: correctness vs write latency vs read pattern.
```

## How it works / Formal theory

Write-through suits read-after-write consistency needs and moderate write rates: cache hit ratio stays high because written data is present, and no stale reads occur. Costs: every write pays cache + DB latency, and write-heavy workloads pollute cache with data that may never be read, evicting hot entries. Implementations include cache libraries with write-through loaders and some distributed caches; the application or cache layer must handle partial failure (cache updated, DB failed) with retries/rollback semantics, which is where real complexity hides.

Write-back is how CPU caches, storage controllers, and some databases (with WAL protection) achieve write performance: coalescing repeated writes to the same key, batching flushes, and absorbing bursts. In application caching (Redis as write-back buffer) it is dangerous without durability: Redis persistence (AOF) narrows but does not close the loss window, and ordering/flush failures create divergence between cache and DB that is hard to reconcile. It fits counters, metrics, and session activity where losing seconds of updates is acceptable, or systems where the cache tier is itself replicated and durable enough to be the primary store for that data.

Write-around pairs naturally with cache-aside reads: writes go to DB and invalidate any cached copy; reads populate cache on demand. It prevents cache pollution from bulk imports, log-like writes, and write-once data, at the cost of first-read misses after every write. Most CRUD systems effectively run write-around plus invalidation. Choosing among the three is choosing where write latency, freshness, and loss risk sit; hybrid policies per data type are normal.

```text
write-through: ack after cache+DB (latency = both, freshness = perfect)
write-back: ack after cache, flush async (loss window = flush interval)
write-around: ack after DB, cache untouched/invalidated (first read misses)
```

```text
Write-through: App ─▶ Cache ─▶ DB ─▶ ack
Write-back:    App ─▶ Cache ─▶ ack        Cache ─async flush─▶ DB
Write-around:  App ─────────▶ DB ─▶ ack    (cache filled later on read)
```

## Worked example

Hypothetical: an IoT platform ingests device state updates at 100,000 writes/s, while dashboards read latest state for a small subset of devices. Write-through to Postgres caps at roughly 20,000 updates/s on the available hardware and pollutes cache with states nobody reads. Write-back through Redis absorbs 100,000/s, coalescing multiple updates per device per second, flushing about 15,000 rows/s to Postgres in batches; losing up to 2 s of state updates on a Redis failure is acceptable because devices re-report every 10 s. Billing-relevant events on the same platform use write-through to the database with idempotency keys — same system, different policy per data criticality, which is the mature answer.

## Comparisons & trade-offs

| Policy | Write latency | Freshness | Loss risk | Cache pollution | Fits |
|---|---|---|---|---|---|
| Write-through | Cache+DB | Perfect | None beyond DB | High for write-heavy | Read-after-write, moderate writes |
| Write-back | Cache only | Cache fresh, DB lags | Flush window | Moderate | Counters, telemetry, coalescable writes |
| Write-around | DB only | Stale until invalidated/TTL | None | None | Write-once, bulk, cache-aside reads |
| Cache-aside + delete | DB + delete | Next read fresh | None | None | General CRUD default |

## Failure modes & traps

- Write-back for money/order data without durable replication, losing acknowledged writes on cache failure.
- Write-through on write-heavy, read-rare data, evicting the hot working set with pollution.
- Partial-failure blindness: cache updated but DB write failed (or vice versa) with no reconciliation path.
- Write-around without invalidation, leaving pre-write values cached until TTL.
- One policy for all data types instead of per-criticality choices.

## Interview follow-ups

**Q: Which policy for a shopping cart?**

Write-through or cache-aside with delete: read-after-write matters, write rate is moderate, loss is user-visible. Write-back only if the cart store itself is durable and replicated.

**Q: How do CPU/storage write-back caches avoid data loss?**

WAL/journaling, battery-backed or persistent memory, and replication — durability machinery application caches usually lack. Do not borrow the pattern without the machinery.

**Q: Write-around vs cache-aside — difference?**

Write-around describes the write path bypassing cache; cache-aside describes app-managed reads populating cache. They are commonly combined: write-around + invalidate + lazy read fill.

**Q: When does write-through hurt hit ratio?**

When writes vastly exceed reads of the same keys: cache fills with never-read data and evicts hot entries. Measure read-after-write probability per data type.

**Q: How do you reconcile write-back divergence?**

Versioned values, flush acknowledgements, dead-letter handling for failed flushes, and periodic anti-entropy comparison. If that sounds heavy, the data probably should not be write-back.

## Cheat sheet

- Write-through: fresh + safe, pays DB latency, pollutes on write-heavy data.
- Write-back: fast + coalescing, loss window = flush interval; needs durability story.
- Write-around: no pollution, first read misses; pairs with cache-aside.
- Choose per data type by criticality, read-after-write need, write/read ratio.
- Partial failure between cache and DB is where designs succeed or fail.

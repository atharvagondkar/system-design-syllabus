---
title: Deduplication in analytics pipelines
group: 14 · Data engineering for systems
order: 279
---
# Deduplication in analytics pipelines

> 14.1 Pipelines & quality · Priority P1

## Definition

Deduplication removes repeated copies of the same logical event or record so counts, sums, and joins reflect reality once. Duplicates arise from client retries, at-least-once delivery, replayed batches, and dual-publish migrations. Exact dedupe keys on a stable unique ID within a retention window; approximate dedupe uses probabilistic structures (Bloom filters, HyperLogLog for distinct counting) when exact state is too large. Dedupe is where at-least-once systems buy back exactly-once *results*.

## Intuition

Networks and retries guarantee duplicates; the only question is whether you remove them deliberately or let them inflate metrics. The intuition is accounting: every event needs an identity, and counting must be idempotent — seeing the same identity twice changes nothing. Where identity is missing, you are guessing, and guesses need error budgets.

## Diagram

```
[At-least-once events] --> [Dedupe: exact set / Bloom / warehouse merge]
                                  |
                                  v
                        [Exactly-once results]
```

## How it works / Formal theory

The foundation is a **client-generated event ID** (UUID) assigned at creation, preserved across retries. Dedupe then becomes set membership: keep IDs seen within a window W; drop repeats. State size drives design:

```
state_bytes ~= events_per_sec x window_seconds x bytes_per_id (16B UUID + overhead)
1M EPS x 24h window x ~32B ~= 2.8 TB  -> too much for memory; tier it
Bloom filter: m bits, k hashes, n items -> false positive p ~= (1-e^(-kn/m))^k
  ~10 bits/item gives p ~= 0.8%; false positives drop real events
```

Tiered design: in-memory/streaming dedupe for recent minutes-hours (Flink keyed state, Redis), warehouse merge for the long tail (partition-level `QUALIFY ROW_NUMBER() OVER (PARTITION BY event_id ORDER BY ingest_time)=1`), and raw bronze retention so dedupe logic itself can be rerun. Window choice follows retry behaviour: SDKs retry for minutes, offline clients for days — dedupe window must cover the realistic duplicate-arrival lag, measured, not guessed. When no ID exists, composite keys (user, timestamp, type, payload hash) approximate identity, with collision risk for genuinely repeated actions (two identical purchases in the same second). For distinct-count metrics, HyperLogLog estimates cardinality in ~12 KB per sketch with ~0.8% error at standard precision (16,384 registers), mergeable across partitions — often preferable to exact dedupe for dashboards.

## Worked example

Hypothetical: clickstream at 70,000 EPS peak, 1.2B events/day, duplicate rate measured at 1.8% (SDK retries on flaky networks). Without dedupe, page-view metrics inflate ~1.8% — enough to fake a growth experiment win. Design: streaming dedupe with 6-hour keyed state catches retries within the session window: state ≈ 70,000 × 21,600 s × ~40 B ≈ 60 GB across the Flink cluster — feasible with RocksDB state backend. Warehouse silver layer applies exact dedupe over trailing 3-day partitions as the authoritative pass, catching offline-client duplicates arriving days later. Gold metrics read only silver. Cost accepted: silver recompute scans 3 partitions daily. Validation: duplicate-rate metric alerted if it moves outside 1–3% band, since a jump signals client or collector bugs, not user behaviour.

## Comparisons & trade-offs

| Method | Accuracy | State/cost | Latency | Fits |
| --- | --- | --- | --- | --- |
| Exact ID set (streaming) | Perfect in window | Large state | Real-time | Session-window retries |
| Warehouse merge dedupe | Perfect in partitions | Scan cost | Batch | Authoritative analytics |
| Bloom filter | Drops ~1% real (tunable) | Tiny | Real-time | Pre-filter, huge volume |
| Composite-key dedupe | Collision-prone | Medium | Either | No-ID legacy sources |
| HyperLogLog distinct | ~1% count error | ~KB per sketch | Real-time | Unique-user dashboards |
| Idempotent producer (Kafka) | Per-producer session only | Built-in | Real-time | Producer retry duplicates |

## Failure modes & traps

- **Window too short**: duplicates arriving after state expiry sail through; size from measured duplicate-lag distribution.
- **ID regeneration on retry**: client mints a new UUID per attempt, defeating dedupe entirely — ID must be assigned at event creation and persisted in the SDK queue.
- **Dedupe key too coarse**: (user, day) collapses legitimate repeated actions; too fine (including ingest timestamp) matches nothing.
- **Bloom false positives silently deleting revenue events**; acceptable for telemetry sampling, not for billing — know which class you are in.
- **Dedupe after aggregation**: sums already inflated; dedupe must precede aggregation or aggregates must be recomputable from deduped raw.
- **State loss on restart** without checkpointing re-admits a duplicate wave.
- Forgetting dedupe in backfills/replays, double-counting history during recovery.

## Interview follow-ups

**Q: Exactly-once end to end — achievable?** A: Exactly-once delivery is not; exactly-once processing effect is, via at-least-once + idempotent dedupe/upserts + transactional commits. Name where each guarantee lives.
**Q: No event IDs in a legacy source. Options?** A: Composite hash keys with measured collision rate, source sequence numbers if any, or accept and quantify inflation; push ID adoption in new SDK versions.
**Q: Dedupe window vs state cost at 1M EPS?** A: Tier it — short exact window in stream, long exact window in warehouse partitions, Bloom pre-filter if memory-bound; show the state maths.
**Q: Duplicates vs legitimate repeats (double-click)?** A: Product semantics decide: same ID = duplicate; distinct IDs = two actions, possibly debounced by UX logic, not pipeline dedupe.
**Q: How do you monitor dedupe health?** A: Duplicate rate by source/version, dedupe state size, late-duplicate rate beyond window; alert on shifts.

## Deep dive — derivations, edge cases and decision rules

Exact deduplication state is a memory-for-time trade: remembering every ID for a window $W$ at rate $\lambda$ costs $\lambda W$ entries, and the only ways out are to shorten $W$, shrink bytes per entry, or accept probabilistic error. A Bloom filter's false-positive rate comes from the probability that all $k$ hashed bits for a fresh item were already set by $n$ inserted items into $m$ bits. Each insertion sets a given bit with probability about $1/m$ per hash, so after $kn$ hash writes a bit remains unset with probability roughly $e^{-kn/m}$, and a false positive needs all $k$ bits set. Minimising over $k$ gives the classic optimum $k = (m/n)\ln 2$, at which about half the bits are set and the error falls exponentially in bits per item.

$$
p \approx \left(1 - e^{-kn/m}\right)^k, \qquad k^{*} = \frac{m}{n}\ln 2, \qquad p_{\min} \approx 0.6185^{\,m/n}
$$

The operational consequence is that error is bought by the bit: going from 8 to 16 bits per item squares the false-positive rate roughly, from about 2.1% to about 0.05%, while exact storage at 32 bytes per ID is 256 bits per item. But a Bloom filter cannot expire individual entries, so long windows need rotating filters — several generations, dropping the oldest — which makes the effective window a sawtooth between $(g-1)$ and $g$ generation lengths. Counting Bloom filters restore deletion at several bits per counter, eroding the space advantage.

**Second example (hypothetical).** A payments webhook receiver sees 8,000 events per second and providers retry for up to 72 hours. Exact state over 72 hours is $8{,}000 \times 259{,}200 \approx 2.07$ billion IDs; at 32 bytes each that is about 66 GB, feasible in a sharded store but not in one process. A Bloom tier at 12 bits per item needs about 3.1 GB with $p \approx 0.6185^{12} \approx 0.3\%$ false positives — roughly 24 genuine webhooks per second wrongly discarded, unacceptable when each might be a payment confirmation. Sensitivity check: halving the window to 36 hours halves exact state to about 33 GB and, if measured retries beyond 36 hours are under 0.01%, loses almost nothing; doubling bits per item to 24 halves nothing but cuts false positives to about $0.6185^{24} \approx 10^{-5}$, under one wrongful drop per ten seconds, at 6.2 GB. The sensitivity that matters is therefore which error you fear: state cost scales linearly with window, while Bloom error scales exponentially with bits, so for high-value events exact state with a measured window usually wins.

Edge cases beyond window sizing: sequential or timestamp-derived IDs whose hash inputs correlate, weakening the independence assumption behind the Bloom maths unless a strong hash mixes them; the same ID legitimately reused across tenants or environments, so the dedupe key must include the namespace or one tenant's event suppresses another's; tombstone expiry races where a duplicate arrives exactly as its entry is evicted during checkpoint restore; payload-identical but genuinely distinct events, such as two identical sensor readings, which composite-key dedupe wrongly merges; Bloom saturation when actual inserts exceed design $n$, after which error climbs steeply rather than gracefully; and deduplication applied before a filter that later changes, so reprocessing raw data under new logic cannot recover events the first pass discarded unless raw retention precedes dedupe.

Decision rules: if a false positive destroys revenue or a legal record, then use exact dedupe and treat Bloom only as a pre-filter whose positives are confirmed against exact state, because exponential error reduction still leaves a nonzero loss rate. If duplicate lag has a measured sharp cutoff, then size $W$ to that cutoff plus margin rather than to the provider's stated maximum, because state cost is linear in $W$. If IDs are absent and composite collisions are plausible, then quantify collision rate on labelled data before deduping, because silent merging is indistinguishable from data loss. If the metric is distinct count rather than event count, then prefer HyperLogLog sketches over dedupe state, because cardinality needs kilobytes, not per-ID memory. If replays and backfills are routine, then keep dedupe downstream of raw retention, because dedupe logic itself will need to be rerun and corrected.

### Sources

- [Apache Kafka documentation — idempotent and transactional producers](https://kafka.apache.org/documentation/)
- [Redis documentation — Bloom filter data type](https://redis.io/docs/latest/develop/data-types/probabilistic/bloom-filter/)

## Cheat sheet

- Stable client event ID, preserved across retries — the whole game.
- State = EPS × window × bytes/ID; tier stream (hours) + warehouse (days).
- Bloom ~10 bits/item ≈ 0.8% false positives; HyperLogLog for distinct counts.
- Dedupe before aggregation; raw retention lets you redo it.
- Size window from measured duplicate lag; monitor duplicate rate as a health metric.
- Exactly-once results = at-least-once delivery + idempotent processing.

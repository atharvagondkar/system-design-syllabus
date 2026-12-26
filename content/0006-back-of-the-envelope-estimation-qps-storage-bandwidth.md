---
title: Back-of-the-envelope estimation: QPS, storage, bandwidth
group: 1 · Interview method & communication
order: 6
---
# Back-of-the-envelope estimation: QPS, storage, bandwidth

> 1.1 Framing the problem · Priority P0

## Definition

Back-of-the-envelope estimation converts product numbers (users, actions, payload sizes) into engineering numbers (queries per second, bytes stored, bits per second) using rounded arithmetic. The goal is order-of-magnitude correctness — distinguishing 500 QPS from 50,000 QPS — because that gap, not the second significant digit, decides whether one database suffices or a fleet is needed.

## Intuition

Estimation is a lie detector for architectures. If your design routes 200,000 writes/s through a single primary, no diagram polish saves it. Conversely, showing that writes are only 40/s licenses a simple design and redirects effort to the read path. Interviewers watch the arithmetic because it reveals whether component choices are derived or recalled.

Round aggressively: a day ≈ 100,000 seconds (86,400), a month ≈ 2.5M seconds, a year ≈ 31.5M seconds. Use powers of ten and keep units attached to every number.

## Diagram

```text
DAU x actions/day / 86,400 = avg QPS --x peak--> peak QPS
                                              |
              +-------------------------------+----------------+
              v                               v                v
        servers = peak /            storage/day =       bandwidth =
        QPS-per-server              writes x bytes      QPS x payload
              |                               |                |
              +---------------+---------------+-------+--------+
                              v
                 Component choices + breakpoints
```

## How it works / Formal theory

Core conversions:

```text
avg QPS        = DAU x actions/user/day / 86,400        (~ /10^5)
peak QPS       = avg QPS x peak factor                  (2-5x; events 10x+)
storage/day    = writes/day x bytes/write
storage total  = storage/day x retention days x replication x index overhead (1.3-2x)
bandwidth      = QPS x payload bytes x 8                (bits/s; mind B vs b)
concurrency    = QPS x latency_seconds                  (Little's Law)
servers needed = peak QPS / QPS-per-server x headroom    (headroom 1.5-2x)
```

Reference capacities (rough, hypothetical-order): a stateless app server handles ~1k–10k simple requests/s; a single relational primary ~10k–50k simple writes/s; a cache node ~100k+ ops/s; a 10 Gbps link moves ~1.25 GB/s. State these as assumptions, not facts of nature.

Sanity-check with two routes: compute storage from writes/day and from total objects × size; if they disagree by 10x, find the arithmetic slip before proceeding. Also check bytes vs bits and MB vs Mb — the classic factor-of-eight error.

Estimation flow in an interview: state inputs, compute read and write QPS separately, compute storage growth and bandwidth, then immediately spend the result: "therefore one primary, read replicas, cache tier" or "therefore partitioning is unavoidable."

## Worked example (hypothetical)

Hypothetical image service: 20M DAU; each views 50 images/day, uploads 1 photo/day; photo 2 MB original, thumbnails total 200 KB; metadata 1 KB/photo.

```text
read QPS   = 20M x 50 / 86,400  = ~11,600/s avg, ~35,000/s peak (3x)
write QPS  = 20M x 1 / 86,400   = ~230/s avg, ~700/s peak
ingress    = 20M x 2 MB/day     = 40 TB/day  (~3.7 Gbps avg)
egress     = 1B views x 200 KB  = 200 TB/day (~18.5 Gbps avg, 55 Gbps peak)
storage/yr = 40 TB/day x 365     = ~14.6 PB/yr originals (x3 replication = 44 PB)
metadata   = 20M x 1 KB/day     = 20 GB/day, 7.3 TB/yr -> one sharded DB tier
```

Conclusions drawn aloud: writes are trivial (one ingestion path, async processing); egress demands a CDN (origin serving 55 Gbps peak is wasteful; 95% edge hit ratio cuts origin to ~3 Gbps); object storage, not a database, holds photos; metadata is the only database-scale problem and it is modest. Every component choice traces to a number.

```text
upload 230/s -> API -> object store -> resize queue -> CDN
view 35k/s peak -> CDN edge (95% hits) -> origin object store
metadata -> DB (photo_id, owner, sizes, created_at)
```

## Comparisons & trade-offs

| Estimate | If underestimated | If overestimated |
|---|---|---|
| Peak QPS | Saturation, queueing collapse at peak | Idle fleet, wasted cost |
| Payload size | Bandwidth/storage shortfall | Overbuilt network, cold tiers unused |
| Retention | Surprise deletion/compliance issue | Paying to store worthless data |
| Replication factor | Durability below target | 3x storage bill for no benefit |
| Cache hit ratio | Database crushed by miss stream | Oversized cache tier |

Aim to be right within 2–3x; then design headroom and breakpoints rather than pretending precision.

## Failure modes & traps

- **Average-only maths**: no peak factor, so the design fails every evening.
- **Unit slips**: bits vs bytes (8x), GB vs GiB (small), per-day vs per-second (10^5x).
- **Forgetting replication and indexes**: raw data × 3 replicas × 1.5 index overhead ≈ 4.5x the naive figure.
- **Estimating then ignoring**: numbers computed but never used to justify a component earn little.
- **False precision**: "11,574 QPS" from guessed inputs; say "~12k/s".

## Interview follow-ups

**Q: DAU unknown?**
A: Assume a tier, show the formula, and give breakpoints: "at 2M DAU one primary; at 200M, partition by user."

**Q: How many servers for 35k peak QPS?**
A: At a hypothetical 2k QPS/server and 50% target utilisation: 35,000 / 1,000 = 35 servers, plus AZ redundancy.

**Q: Storage grows 40 TB/day — when does it hurt?**
A: Cost and backup/restore time; tier originals to colder storage after N days, keep thumbnails hot.

**Q: Bandwidth or QPS the binding constraint?**
A: Compare both: small payloads bind on QPS/CPU, large media binds on Gbps and egress cost.

**Q: How do you handle viral spikes in estimates?**
A: Separate steady peak (3x) from event peak (10–50x on one key); solve the latter with caching/aggregation, not fleet size.

## Cheat sheet

- Day ≈ 86,400 s ≈ 10^5 s; peak = avg × 2–5.
- QPS = DAU × actions/day ÷ 86,400; bandwidth = QPS × bytes × 8.
- Storage = writes × size × retention × replication × ~1.5 overhead.
- Concurrency = QPS × latency; servers = peak ÷ per-server × headroom.
- Every estimate must buy a decision; state breakpoints at 10x.

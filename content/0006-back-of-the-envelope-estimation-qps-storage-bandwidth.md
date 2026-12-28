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

## Deep dive — derivations, edge cases and decision rules

### Error propagation and why rounding direction matters

An estimate is a product of uncertain factors, so its error is multiplicative: if DAU is uncertain by $2\times$, actions per day by $2\times$, and peak factor by $1.5\times$, the QPS estimate is uncertain by up to $6\times$ in the worst case, or about $\sqrt{(\ln 2)^2 + (\ln 2)^2 + (\ln 1.5)^2}$ in log space if errors are independent — roughly a $2.7\times$ one-sigma band. That derivation justifies both aggressive rounding and explicit headroom: quoting three significant figures from inputs known within a factor of two is theatre, while provisioning exactly at the point estimate has perhaps a coin-flip chance of being undersized. Round capacity inputs up and per-server capability down, so rounding errors stack toward safety. The full sizing chain for a stateless tier is

$$
N_{\text{servers}} = \frac{Q_{\text{peak}}}{q_{\text{server}} \times \rho_{\text{target}}} \times \frac{z}{z-1},
$$

where $q_{\text{server}}$ is measured throughput per server at acceptable latency, $\rho_{\text{target}}$ the utilisation you are willing to run at peak (often $0.5$–$0.7$), and $z/(z-1)$ the zone-loss factor for $z$ zones: with three zones, losing one removes a third of capacity, so you provision $1.5\times$ the bare requirement. Candidates routinely omit both $\rho_{\text{target}}$ and the zone factor, understating fleet size by $2$–$3\times$ while believing they added headroom.

### Second worked example and sensitivity (hypothetical)

Hypothetical voice-note feature: 80M DAU, $5\%$ send one 30-second note daily, encoded at 32 kbit/s, each note heard by an average of 3 recipients, retained 1 year. One note is $32{,}000 \times 30 / 8 = 120$ KB. Writes are $4\text{M}$ notes/day, about $46$/s average and perhaps $200$/s peak — trivial. Ingress is $4\text{M} \times 120$ KB $= 480$ GB/day, roughly $44$ Mbit/s average. Egress triples that to about $1.44$ TB/day. Storage for a year is $480 \times 365 \approx 175$ TB raw, about $525$ TB at replication factor three, before any transcoded variants. Sensitivity: if the codec were uncompressed-quality audio at $256$ kbit/s, every byte figure multiplies by eight and storage exceeds $4$ PB replicated, flipping the design toward aggressive transcoding and tiered retention; if notes are deleted after listening, retention collapses from a year to days and storage stops mattering entirely. The estimate's job is to reveal that retention policy and codec choice, not QPS, are the decisions worth discussing — a conclusion invisible until the arithmetic is done.

### Edge cases and failure analysis

Estimates fail by omission more than by arithmetic. Egress is forgotten while ingress is computed, yet cloud billing and CDN necessity live on the egress side. Retry amplification is omitted: at a $10\%$ timeout rate with one retry each, offered load rises by about $11\%$, and under overload the retry fraction climbs, feeding the collapse it responds to. Index and metadata overhead is omitted, turning a storage figure $4$–$6\times$ too small once replication and secondary indexes land. Growth is omitted: a system sized for today's DAU with $10\%$ monthly growth needs $3.1\times$ capacity in a year, so state the date at which the design saturates. Finally, distribution shape is omitted — mean payload size misleads when the top $1\%$ of uploads are hundred-megabyte videos that dominate bytes while barely registering in operation counts; estimate bytes from the byte-weighted distribution, not the count-weighted one.

### Decision rules and thresholds

Compute reads and writes separately, then storage, bandwidth, and concurrency, and spend each number on a decision in the same breath. Cross-check by a second route — total objects times size versus daily growth times retention — and investigate any disagreement beyond $2\times$ before proceeding. Treat a component as safe when estimated peak load sits below about a third of its known ceiling, as needing replicas or caching between a third and the ceiling, and as requiring partitioning or a different mechanism above it. Always state the $10\times$ breakpoint: which resource saturates first, and what changes then. An estimate that ends without a breakpoint and a decision is arithmetic, not engineering.

### Sources

- Google, Site Reliability Engineering, Production Services Best Practices: https://sre.google/sre-book/service-best-practices/
- Little, A Proof for the Queuing Formula $L = \lambda W$, Operations Research 9(3), 1961; journal page at https://doi.org/10.1287/opre.9.3.383

## Cheat sheet

- Day ≈ 86,400 s ≈ 10^5 s; peak = avg × 2–5.
- QPS = DAU × actions/day ÷ 86,400; bandwidth = QPS × bytes × 8.
- Storage = writes × size × retention × replication × ~1.5 overhead.
- Concurrency = QPS × latency; servers = peak ÷ per-server × headroom.
- Every estimate must buy a decision; state breakpoints at 10x.

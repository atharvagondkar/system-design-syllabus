---
title: Powers of two and data-size fluency
group: 1 · Interview method & communication
order: 8
---
# Powers of two and data-size fluency

> 1.2 Estimation & API design · Priority P1

## Definition

Data-size fluency is the ability to convert between bytes, KB, MB, GB, TB, PB and record counts mentally, using powers of two (2^10 ≈ 10^3) and powers of ten interchangeably at estimation accuracy. It covers per-record size estimation — how big a tweet, a photo metadata row, a log line is — and aggregate maths such as "1M records/day × 1 KB = 1 GB/day."

## Intuition

Estimation stalls when arithmetic stalls. If converting "500M users × 2 KB profile" requires a calculator and thirty seconds of silence, the interview loses momentum and the numbers stop guiding design. Fluency makes size a reflex: you see a payload, you know its storage and bandwidth consequences within seconds, and you can spot a claim that is off by 1000x — the difference between a database problem and an object-storage problem.

## Diagram

```text
2^10 ~ 1 KB --> 2^20 ~ 1 MB --> 2^30 ~ 1 GB --> 2^40 ~ 1 TB --> 2^50 ~ 1 PB
 records x bytes/record x replication x index overhead = stored bytes
 1M x 1 KB = 1 GB        1B x 1 KB = 1 TB        1 Gbps = 125 MB/s
```

## How it works / Formal theory

The ladder, with the 2^10 ≈ 1000 approximation (error ~2.4% per step, irrelevant for estimation):

```text
2^10 = 1,024        ~ 1 thousand     1 KB
2^20 = 1,048,576    ~ 1 million      1 MB
2^30                ~ 1 billion      1 GB
2^40                ~ 1 trillion     1 TB
2^50                ~ 1 quadrillion  1 PB
2^60                                 1 EB
```

Useful anchors:

```text
1 byte = 8 bits;  1 Gbps = 125 MB/s;  10 Gbps = 1.25 GB/s
1M records x 1 KB = 1 GB      1B records x 1 KB = 1 TB
1 KB/s sustained  = ~86 MB/day     1 MB/s = ~86 GB/day
1 GB/day          = ~12 KB/s average bandwidth
```

Per-record size estimation: count fields, round up. A user profile: ID 8 B, name 50 B, email 50 B, timestamps 16 B, flags/padding → call it 256 B–1 KB with indexes and row overhead. Text is small (a 280-character post ≈ 300 B; with metadata and indexes, budget 1 KB). Media is large (photo 2–5 MB, minute of HD video 50–100 MB). JSON inflates: field names repeat per record, numbers are text; budget 2–5x the binary size.

Aggregate formula with the multipliers people forget:

```text
stored = records x bytes/record x replication (x3 typical)
         x index overhead (1.3-2x) x retention/compaction factor
1B posts x 1 KB x 3 x 1.5 = 4.5 TB   (not 1 TB)
```

Time conversions pair with sizes: seconds/day 86,400 ≈ 10^5; seconds/month ≈ 2.6M; seconds/year ≈ 31.5M ≈ 3×10^7. Hence 1,000 writes/s ≈ 86M/day ≈ 31B/year.

## Worked example (hypothetical)

Hypothetical messaging metadata: 300M users, each sends 30 messages/day; stored message 500 B including indexes; retention 2 years; replication 3x.

```text
messages/day = 300M x 30 = 9B/day  (~104,000/s avg)
raw/day      = 9B x 500 B = 4.5 TB/day
2 years raw  = 4.5 x 730 = ~3.3 PB
with repl.   = ~9.9 PB  -> partitioned store, tiered retention is mandatory
bandwidth in = 4.5 TB/day = ~52 MB/s = ~420 Mbps average ingress
```

Contrast profile data: 300M × 1 KB = 300 GB raw, 900 GB replicated — fits comfortably in a sharded relational tier or even large-memory nodes. Same user count, wildly different systems: messages are a petabyte partitioning problem, profiles are not. Saying both numbers aloud is the skill.

```text
profiles: 300 GB  -> DB tier, cache hot subset in RAM
messages: 3.3 PB  -> partitioned append store, cold tier after 90 days
media:    separate object storage, never in the message table
```

## Comparisons & trade-offs

| Unit confusion | Factor | Consequence |
|---|---|---|
| Bits vs bytes | 8x | Bandwidth under-provisioned |
| GB (10^9) vs GiB (2^30) | 1.074x | Minor; ignore in estimates |
| MB vs MiB in cloud billing | ~5% | Cost estimate drift |
| Raw vs replicated+indexed | 4–6x | Storage budget blown |
| Per-day vs per-second | ~10^5x | Catastrophic QPS error |

## Failure modes & traps

- **Forgetting indexes and replication**: the naive product is 4–6x too small.
- **Averaging record size under skew**: mean photo 2 MB hides 50 MB video uploads dominating bytes.
- **JSON size blindness**: verbose field names can triple small-record size; compress or use binary formats on hot paths.
- **Retention amnesia**: "store everything forever" converts GB/day into PB/year silently.
- **Precision theatre**: reporting 4.37 TB from guessed inputs; round to ~4.5 TB and move on.

## Interview follow-ups

**Q: How big is a typical database row?**
A: Budget 0.5–2 KB with indexes for user/content records; text-only entities sit at the low end.

**Q: 10 Gbps link — how many 2 MB photos/second?**
A: 1.25 GB/s ÷ 2 MB ≈ 625 photos/s theoretical; plan ~70% utilisation, ~440/s.

**Q: When does data stop fitting on one machine?**
A: RAM-resident working set beyond ~100s of GB, or storage beyond a few TB with backup-time constraints — then partition.

**Q: Estimate log volume for 50k QPS.**
A: At 1 KB/log line: 50 MB/s = 4.3 TB/day; sampling or structured aggregation becomes necessary.

**Q: Why approximate 2^10 as 1000?**
A: Error is ~2.4%, far below input uncertainty; speed beats exactness in estimation.

## Deeper mechanics

A useful drill is converting in both directions until it is reflexive: 5 TB/day is 5,000 GB/day, about 58 MB/s average, about 460 Mbps before peak factor; conversely a 10 Gbps link saturated all day moves roughly 108 TB. Record-size intuition deserves the same drill. A UUID is 16 bytes binary but 36 characters as text; a timestamp is 8 bytes; an IPv4 address 4 bytes. Index entries typically cost 20–50 bytes each once key, pointer and page overhead are counted, so a table with three secondary indexes may store more index bytes than row bytes. Compression changes the picture for text-heavy records: JSON logs often shrink 5–10x, which is why storage estimates should state whether they are raw or compressed. Finally, remember the difference between capacity and throughput sizing: 10 TB stored is a capacity question, but restoring 10 TB at 500 MB/s takes about 5.5 hours, which may violate recovery objectives long before disk space runs out. Backup, restore and re-replication bandwidth belong in every large-storage estimate.

## Cheat sheet

- 2^10≈1K, 2^20≈1M, 2^30≈1G, 2^40≈1T; KB→MB→GB→TB→PB steps of ~1000.
- 1M×1 KB=1 GB; 1B×1 KB=1 TB; 1 MB/s≈86 GB/day; 1 Gbps=125 MB/s.
- Stored = records × size × replication × index overhead (expect 4–6x raw).
- Text records ~0.3–1 KB; photos MBs; video 10s of MB/minute.
- Seconds: day 8.64×10^4, year 3.15×10^7.

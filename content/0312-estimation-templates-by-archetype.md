---
title: Estimation templates by archetype
group: 16 · Case playbooks & pattern recognition
order: 312
---
# Estimation templates by archetype

## Definition
Estimation templates by archetype are reusable arithmetic skeletons for back-of-the-envelope sizing: given daily users, actions per user, and payload sizes, derive QPS, storage per year, bandwidth, and cache or shard counts. Each archetype (feed, chat, media, metrics, search) has a characteristic dominant term — fan-out writes, connection count, egress bytes, ingest rate — and the template ensures that term is estimated first and the negligible terms are consciously dropped.

## Intuition
Estimation is not about precision; it is about orders of magnitude that choose architectures. Whether writes are 100 QPS or 100,000 QPS decides between one database and a sharded fleet. Templates prevent the two classic errors: forgetting a multiplier (followers per post, replicas per object, retention days) and polishing a term that does not matter while the dominant term goes uncomputed.

## Diagram

```
DAU x actions/day / 86400 = avg QPS;  peak ~= 3x avg
writes/day x bytes x 365 x replication = storage/year
```

## How it works / Formal theory
Start from anchors everyone should carry: a day ≈ 86,400 s ≈ 10^5 s, so 1M requests/day ≈ 12 QPS average; peak is typically 2-5× average for consumer traffic, more for event-driven spikes. Then apply the archetype skeleton:

```
generic:      QPS = DAU × actions/user/day / 86400;  peak ≈ 3× avg
storage/yr  = writes/day × bytes/write × 365 × replication factor
bandwidth   = QPS × payload bytes (watch bits vs bytes: ×8)
feed:         fan-out writes = posts/day × avg followers (use median + celebrity tail)
chat:         connections = concurrent users; msg QPS = users × msgs/day / 86400
media:        ingest GB/day; egress = views × bitrate × duration; CDN offload %
metrics:      points/s = hosts × series/host × samples/s; rollup ratio 10-100×
search:       index size ≈ docs × avg terms × posting bytes; QPS by query volume
cache:        working set = hot keys × value size; hit ratio from skew (Zipf)
shards:       max(throughput need, storage need, connection need) per shard limits
```

Rules of thumb for shard limits (order-of-magnitude, state them as assumptions): a relational primary handles roughly 1-10k simple writes/s; a Redis node ~100k ops/s and tens of GB RAM; a Kafka partition sustains ~10 MB/s comfortably. Availability and replication multiply storage, not QPS. Retention converts rates to totals: 1 TB/day with 90-day retention is 90 TB before replication, 270 TB at RF=3. Always compute both average and peak, and state which one sizes which component: queues and storage size on totals, serving fleets on peak.

Sensitivity narration matters: "if followers average 200 not 50, fan-out writes quadruple and we switch celebrities to read-time merge" shows the estimate driving a decision. Round aggressively (π≈3, day≈10^5 s) and keep units attached to every number.

## Worked example
Hypothetical chat app: 50M DAU, 40 messages/user/day → 2B messages/day ≈ 23k msg/s average, ~70k peak. Message stored at ~200 bytes plus index overhead ×2 → 800 GB/day written; 1-year retention with RF=3 → ~875 TB, which forces tiered storage (hot 90 days on SSD-backed store, older in object storage) or a shorter hot window. Connections: 10% of DAU concurrent at peak = 5M sockets; at 50k connections per gateway node, 100 nodes before redundancy. Bandwidth: 70k msg/s × 200 B ≈ 14 MB/s — trivial, proving connections and storage, not bandwidth, dominate this archetype.

## Comparisons & trade-offs
| Archetype | Dominant term | Usually negligible | Sizing decision it drives |
|---|---|---|---|
| Feed | fan-out writes | post payload size | write vs read fan-out, celebrity split |
| Chat | concurrent connections | bandwidth | gateway fleet, presence design |
| Video | egress bytes | metadata QPS | CDN, encoding ladder |
| Metrics | ingest points/s | query QPS | rollups, retention tiers |
| Search | index size, query fan-out | doc write rate | shard count, replica count |
| Payments | txn correctness, not volume | storage | ledger design over scale-out |
| Rate limiter | counter update rate | payload | local vs distributed counters |
| File sync | bytes + dedupe ratio | metadata QPS | chunking, delta sync |

## Failure modes & traps
Using averages to size peak-serving fleets; forgetting replication and index overhead (often 2-3× raw data); mixing bits and bytes in bandwidth; estimating storage without retention; applying mean followers when the distribution is power-law and celebrities dominate fan-out. Another trap is false precision — "37,412 QPS" from guessed inputs — which signals misunderstanding; round and give ranges. Finally, estimating everything equally: spend arithmetic on the dominant term and explicitly dismiss the rest with a one-line justification.

## Interview follow-ups
**Q: Numbers unknown — what do you assume?** A: State assumptions (DAU, actions, payload), compute, and note which assumption the design is sensitive to.
**Q: Peak-to-average ratio?** A: 2-5× consumer, higher for live events; queues absorb spikes, serving fleets size to peak or autoscale with headroom.
**Q: When does estimation change the design?** A: At thresholds: single DB vs sharding, fan-out strategy, cache feasibility, CDN necessity — name the threshold you crossed.
**Q: Storage estimate seems huge — levers?** A: Retention tiers, compression, dedupe, rollups/downsampling, replication factor, cold object storage.
**Q: How precise should you be?** A: Within 2-3× is success; orders of magnitude choose architecture.

## Cheat sheet
- Day ≈ 10^5 s; 1M/day ≈ 12 QPS avg; peak 2-5× avg.
- Storage = rate × size × retention × replication (× index overhead ~2).
- Per archetype, find the dominant term first: fan-out, connections, egress, ingest.
- Shard rules: SQL primary ~1-10k writes/s; Redis ~100k ops/s; Kafka partition ~10 MB/s.
- Round hard, keep units, narrate sensitivity to the shakiest assumption.

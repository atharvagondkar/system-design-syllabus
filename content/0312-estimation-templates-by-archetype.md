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

## Deep dive — derivations, edge cases and decision rules

### Error propagation in multiplicative estimates
Most capacity estimates multiply several guessed factors: users $\times$ actions $\times$ bytes $\times$ replication $\times$ retention. If each factor has independent relative uncertainty, variances of logarithms add:

$$\sigma_{\log T}^2=\sum_i \sigma_{\log x_i}^2,\qquad T=\prod_i x_i$$

Four factors each uncertain by a factor of about $1.5$ (log standard deviation near $0.4$) combine to log standard deviation $0.8$, roughly a $2.2\times$ one-sigma range. This is why point estimates are theatre and ranges are engineering. Dominant-term analysis follows: the factor with the largest uncertainty and largest exponent deserves measurement, while precise knowledge of a small additive term barely moves the total. Peak estimation has a similar structure. If daily traffic concentrates into $H$ active hours, average QPS during those hours is daily volume divided by $3600H$, not by $86{,}400$. A service with $86.4$ million requests/day averages $1{,}000$ QPS over a day but $4{,}000$ QPS if concentrated into six hours, before any within-hour burst factor.

### Photo backup, varying deduplication and retention
Consider a hypothetical photo-backup service with $30$ million users uploading $6$ photos/day at $3$ MB each. Ingest is $180$ million photos/day, or $540$ TB/day before deduplication. Average upload rate is about $2{,}083$ photos/s, but evening concentration into five hours raises it to roughly $10{,}000$ photos/s, and bandwidth at peak reaches about $30$ GB/s, or $240$ Gbps, before protocol overhead. Sensitivity to deduplication is large: if $35\%$ of bytes are duplicates or near-duplicates already stored, unique ingest falls to $351$ TB/day. Retention policy matters more. Keeping originals indefinitely at replication factor $3$ implies about $1.05$ PB/day of physical storage growth after dedupe, absurd without erasure coding and tiering. With erasure coding overhead $1.4\times$ instead of $3\times$, growth falls to about $491$ TB/day. If average photo size rises to $5$ MB with newer phones, all byte figures scale by $1.67\times$, while metadata QPS stays unchanged, showing which subsystem each assumption stresses.

### Estimation errors that change architecture
Forgetting index overhead underestimates database storage by two to three times. Counting registered users instead of daily active users inflates QPS, while ignoring bots and retries underestimates it. Retry storms multiply load precisely during incidents: if clients retry three times with no backoff, a partial outage can triple offered load. Fan-out estimates using mean followers hide celebrity tails that dominate write bursts. Bandwidth calculations confuse bits and bytes, an eightfold error. Cache sizing from total dataset size rather than working set leads to either waste or useless hit ratios. Retention multiplied by replication is often missed until the storage bill arrives. Finally, estimating only steady state ignores backfills, migrations, and reprocessing, which can exceed production load for days.

### Threshold rules for acting on estimates
If peak QPS is within $3\times$ of a single node's proven capacity, then design for horizontal scaling even if average load looks trivial. If storage growth exceeds $100$ TB/day after replication, then evaluate erasure coding, compression, and lifecycle tiering before launch. If one assumption changes the answer by more than $5\times$, then present both branches and name the measurement that would resolve it. If traffic concentrates into under eight hours, then size serving fleets on active-hour QPS, not daily average. If retry behaviour is unknown, then assume at least $2\times$ offered load during dependency failure and require backoff with jitter. If working set fits in RAM with $50\%$ headroom, then caching is a primary strategy; if it exceeds RAM by $10\times$, then cache only the proven hot slice. If estimates land within $2$--$3\times$, then stop refining and move to design decisions.

Presenting estimates as ranges also improves negotiation. A storage forecast of $400$--$900$ TB with named drivers invites discussion about retention and compression, whereas a single figure invites false confidence. The range should narrow only when a driver is measured, not because a deadline demands certainty the inputs cannot support.

### Sources
- [AWS Well-Architected Framework](https://aws.amazon.com/architecture/well-architected/)
- [Google SRE service level objectives](https://sre.google/sre-book/service-level-objectives/)

## Cheat sheet
- Day ≈ 10^5 s; 1M/day ≈ 12 QPS avg; peak 2-5× avg.
- Storage = rate × size × retention × replication (× index overhead ~2).
- Per archetype, find the dominant term first: fan-out, connections, egress, ingest.
- Shard rules: SQL primary ~1-10k writes/s; Redis ~100k ops/s; Kafka partition ~10 MB/s.
- Round hard, keep units, narrate sensitivity to the shakiest assumption.

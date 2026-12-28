---
title: Storage cost modelling
group: 8 · Storage & files
order: 174
---
# Storage cost modelling

## Definition
Storage cost modelling estimates the total cost of storing and serving data over time, including capacity ($/GB-month by tier), redundancy overhead (replication/erasure coding), requests and operations, data transfer/egress, retrieval fees, minimum-duration charges, and the growth rate of the dataset. The output is a monthly/annual cost curve per design option, not a single $/GB figure.

## Intuition
Storage looks deceptively cheap — cents per GB-month — so designs ignore it until egress, request charges, or replication multipliers produce a bill nobody predicted. The discipline is to model the whole lifecycle: how data arrives, how often it is read, how long it lives, what redundancy it carries, and how it leaves. Most surprises come from movement (egress, retrieval) and multiplication (replicas, versions, derivatives), not from raw capacity.

## Diagram

```
Stored bytes x tier price  +  requests x price  +  egress x price
        |                           |                     |
        +-----------> [Total $/month + unit cost] <-------+
```

## How it works / Formal theory
Build the model from quantities you can estimate: ingest rate, retention, read/write request rates, average object size, egress volume, redundancy factor.

```
stored_bytes(t) = ingest_rate x retention   (steady state, before redundancy)
capacity_cost   = stored_bytes x redundancy_overhead x tier_price
request_cost    = (PUTs + GETs) x per_request_price
egress_cost     = bytes_out x egress_price   (often $0.05-0.09/GB, CDN cheaper)
total_monthly   = capacity + requests + egress + retrieval + monitoring fees
```

Growth compounds: data growing 5%/month doubles in 14 months; model at 12/24 months, not just today. Tiering changes capacity price by 2–20× but adds retrieval/minimum-duration terms. Small objects invert the economics: 100 million 10 KB objects are 1 TB of capacity (~$23/month hot) but request charges, metadata, and minimum billable sizes dominate. Egress is frequently the largest line for media: serving 1 PB/month at $0.05/GB is $50,000, dwarfing the $23,000 to store that petabyte hot for a month — hence CDNs and cache-hit-ratio engineering. Reserved/committed-use discounts and lifecycle automation are modelled as multipliers with expiry dates, not permanent facts. Sensitivity analysis on the two or three dominant terms beats false precision on the rest.

## Worked example
Hypothetical: a photo service ingests 5 TB/day of originals, keeps derivatives at 30% of original size, retains everything. After one year stored data ≈ 5 × 365 × 1.3 ≈ 2.37 PB and growing 195 TB/month. All-hot at $0.023/GB-month: year-end capacity cost ≈ $54,600/month and rising. Tiering originals older than 90 days (75% of bytes) to infrequent-access at $0.0125 and older than a year to archive at $0.004 cuts blended price to roughly $0.010/GB, about $23,700/month. Reads: 300 TB/month egress via CDN at a hypothetical $0.02/GB = $6,000; direct from storage at $0.05 would be $15,000. Requests: 2 billion GETs/month at $0.0004/1,000 = $800. The model shows capacity tiering and egress path matter; request pricing is noise at this object size — the opposite conclusion from a small-object workload.

Unit economics tie the model to the product: cost per user, per upload, per view, or per GB retained, tracked over time. A storage bill growing in line with revenue is a different conversation from one growing because retention is infinite and derivatives are never expired. Presenting both the absolute curve and the unit curve lets stakeholders choose retention and quality trade-offs with eyes open, instead of discovering them in a finance review.

Tagging and showback close the loop: when each team sees the storage and egress cost of its features, retention defaults get challenged and orphaned datasets get deleted. A model nobody owns drifts from reality within quarters, so reconcile modelled versus billed cost monthly and investigate variances above a threshold.

## Comparisons & trade-offs

| Cost component | Scales with | Typical trap |
|---|---|---|
| Capacity | Bytes × redundancy × tier | Forgetting replicas/versions/derivatives |
| Requests | Object count, access rate | Small objects make this dominate |
| Egress | Bytes served out | Largest line for media; CDN mitigates |
| Retrieval | Archive reads | Restore events spike unexpectedly |
| Minimum duration | Early delete/move | Churny data in archive tiers |
| Growth | Ingest − deletion over time | Modelling today only |

## Failure modes & traps
- Quoting $/GB-month as "the storage cost" while egress is 3× larger.
- Forgetting redundancy: 3× replication triples raw capacity; EC overhead and cross-region copies add more.
- Versions, soft-deletes, snapshots, and derivatives silently multiplying stored bytes.
- Archive tiers for data deleted within minimum duration, paying for time not used.
- Modelling steady state when retention is infinite: cost grows linearly forever.
- Ignoring per-object monitoring/metadata fees on billions of small objects.

## Interview follow-ups
**Q1: Estimate storage cost for a video platform, 1M uploads/day.** State assumptions: average size, derivatives multiplier, retention, tiering, egress per view. Multiply through; identify dominant term (usually egress + capacity growth).
**Q2: When do request costs dominate?** Many small objects accessed frequently; fix by packing, caching, or larger objects.
**Q3: How do you cut a storage bill by half?** Tier cold data, expire versions/derivatives, compress/transcode efficiently, dedupe, negotiate committed pricing — in order of measured contribution.
**Q4: Why model 24 months out?** Growth compounds; today's cheap design is next year's budget problem, and tiering/retention decisions have long tails.

## Deep dive — derivations, edge cases and decision rules

A storage model is a sum of terms with different scaling variables, and the derivation discipline is to keep them separate until the final addition. Capacity scales with bytes and time; requests scale with object count and access rate; egress scales with bytes leaving; retrieval scales with bytes restored. The crossover conditions are where design decisions live. Request cost dominates capacity cost when object size $s$ satisfies

$$\frac{r \cdot p_{req}}{s \cdot p_{cap}} > 1 \quad\Longleftrightarrow\quad s < \frac{r \cdot p_{req}}{p_{cap}}$$

where $r$ is reads per object per month, $p_{req}$ the per-request price, and $p_{cap}$ the per-GB-month price. With $p_{req} = \$4\times10^{-7}$ per GET, $p_{cap} = \$0.023$ per GB-month, and $r = 100$ reads monthly, the crossover is $s < 1.7$ MB: below that size you are buying requests, not storage, and packing or caching beats tiering. Growth deserves the same treatment: with ingest $I$ bytes/month, retention $T$ months, and monthly growth $g$, stored bytes approach $I \cdot T$ only if retention is finite; with infinite retention and growth, bytes follow $I \cdot ((1+g)^t - 1)/g$, so cost curves bend upward and any "steady state" claim is false. Discounts such as committed-use or reserved capacity multiply only the capacity term, never egress, so a 40% capacity discount on an egress-dominated workload moves the total by a few percent — a common modelling error in vendor negotiations.

Hypothetical second example: a telematics platform stores vehicle sensor blobs of 8 KB each, 40 million new objects per day, retained 13 months, each object read on average twice. Steady-state object count is $40\mathrm{M} \times 395 \approx 15.8$ billion objects holding about 126 TB. Capacity at \$0.023/GB-month is roughly \$2,900/month — apparently cheap. But PUT requests alone are 1.2 billion per month; at a hypothetical \$0.005 per 1,000 PUTs that is \$6,000/month, already double capacity, and per-object metadata, inventory, and lifecycle-scanning costs scale with the 15.8 billion count, not the 126 TB. Packing each vehicle's day of blobs into one 2 MB archive object cuts object count by about 250×: PUTs fall to roughly \$24/month and capacity is unchanged. Sensitivity: if retention doubles to 26 months, capacity doubles but request cost is flat, so packing matters less and tiering the older half to archive at one sixth the price saves about \$2,400/month. The model, not intuition, tells you which lever to pull first.

Edge cases hide in billing granularity. Minimum billable object sizes mean a 1 KB object in an archive tier may be billed as 128 KB, a 128× multiplier invisible in per-GB quotes. Versioning with lifecycle rules that expire current versions but not noncurrent ones quietly retains everything. Cross-region replication charges for both the second copy's capacity and the transfer between regions, and replication of delete markers and metadata adds requests. Early-deletion charges convert archive tiering into a loan: deleting at month two of a 180-day minimum bills the remaining four months, so churny datasets can cost more archived than hot. Egress pricing often tiers by volume and destination, and egress to the same provider's compute may be free while egress to the internet is not, which can invert an architecture decision about where analytics runs.

Decision rules: always model at 12 and 24 months with explicit growth, and report cost per unit (per user, per upload, per retained GB) alongside the total. If average object size is under 100 KB, evaluate packing before any tiering. If egress exceeds 40% of the modelled total, evaluate CDN or compute-colocation before negotiating capacity discounts. Reconcile model against bill monthly and investigate variance above 10%. Treat any tier with a minimum duration as unsuitable for data whose deletion probability within that window exceeds about 20%.

### Sources
- [Amazon S3 pricing](https://aws.amazon.com/s3/pricing/)
- [Google Cloud Storage pricing](https://cloud.google.com/storage/pricing)## Cheat sheet
- Total = capacity×redundancy + requests + egress + retrieval + minimums.
- Steady-state bytes = ingest rate × retention; infinite retention grows forever.
- Egress often exceeds capacity cost for served media; CDN changes the maths.
- Small objects: requests/metadata dominate. Large objects: capacity/egress dominate.
- Model growth at 12/24 months; sensitivity-test dominant terms.
- Count versions, snapshots, derivatives, and replicas as stored bytes.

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

## Cheat sheet
- Total = capacity×redundancy + requests + egress + retrieval + minimums.
- Steady-state bytes = ingest rate × retention; infinite retention grows forever.
- Egress often exceeds capacity cost for served media; CDN changes the maths.
- Small objects: requests/metadata dominate. Large objects: capacity/egress dominate.
- Model growth at 12/24 months; sensitivity-test dominant terms.
- Count versions, snapshots, derivatives, and replicas as stored bytes.

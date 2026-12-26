---
title: Capacity and saturation forecasting
group: 12 · Observability
order: 250
---
# Capacity and saturation forecasting

## Definition
Capacity and saturation forecasting predicts when resources — CPU, memory, disk, connections, queue throughput, third-party quotas, IP addresses, database IOPS — will exhaust under expected growth, early enough to act. Saturation is how full a resource is (queueing begins well before 100%); forecasting combines current utilisation, growth trend, seasonality, and planned launches into time-to-exhaustion estimates with headroom policy. The output is decisions: scale, optimise, buy commitments, raise quotas, or shed load — made weeks ahead instead of during the incident where the resource runs out.

## Intuition
Systems rarely fail from average load; they fail when a saturating resource crosses the knee of the queueing curve during a peak. Forecasting is buying time: quota increases take days, hardware and commitments take weeks, architecture changes take quarters. The discipline is knowing, per critical resource, current headroom, burn rate, and the date headroom ends — with uncertainty stated.

## Diagram

```
[Utilisation + growth + seasonality] --> [Time-to-exhaustion forecast]
        |  headroom policy + lead time
        v
[Alert at 30/14/7 days-to-full] --> [Scale / archive / raise quota]
```

## How it works / Formal theory
**Method.** (1) Inventory saturable resources per service: compute, memory, disk capacity and IOPS, network, connection/thread pools, file descriptors, DB storage/connections, queue consumer throughput, cache memory, rate limits/quotas (cloud API, third-party), certificate/IP/partition counts. (2) Measure utilisation at peak (p95/p99 of peak windows, not daily average) and saturation signals (queue length, wait time, throttling events). (3) Model growth: trend from 4–12 weeks, seasonality (weekly, monthly, annual peaks — retail Q4, tax season), and step changes from launches/marketing. Simple linear/exponential fits with confidence bands beat false precision; decompose traffic growth vs per-request cost growth (a deploy making requests 20% heavier is capacity consumption). (4) Time-to-exhaustion:

```
days_to_full = (capacity - current_peak_usage) / daily_growth_of_peak_usage
alert when days_to_full < procurement/lead time + safety margin
```

(5) Headroom policy: operate critical resources below a ceiling at peak (e.g. 60–70% for latency-sensitive CPU, given queueing non-linearity; disk forecast to alert at 30/14/7 days-to-full), sized to absorb AZ loss or instance failure where applicable (N+1/N+2). Load testing validates the capacity model: measured max throughput at SLO latency per unit, multiplied by units, compared against forecast peak.

**Saturation specifics.** Disk is unforgiving (hard wall, often at 3 a.m. via log growth); memory saturation shows as GC pressure/OOM; connection pools saturate as wait queues; downstream quotas saturate as throttling errors. Each needs its own forecast and alert, owned by the service team, reviewed on a cadence (weekly capacity review for fast-growing systems). Cost coupling: headroom is insurance with a premium — FinOps and capacity planning are the same conversation from opposite sides.

## Worked example
Hypothetical: an orders database grows 45 GB/week net (data + indexes), currently 1.9 TB on 3 TB provisioned storage with IOPS headroom shrinking similarly. Days-to-full at current growth: (3,000−1,900)/45 ≈ 24 weeks — comfortable. But a planned marketplace launch is modelled to triple order volume in 8 weeks, lifting growth to ~120 GB/week by then; recomputed exhaustion lands ~14 weeks out, inside the window where storage expansion plus index rebuild needs scheduling. Actions: enable storage autoscaling with a cap and alerts at 70/85%, archive orders older than 2 years to object storage (removing 600 GB), and add partition pruning to cut index growth. Separately, API quota with a payment provider: peak usage 78% of quota, growing 4%/week → exhaustion in ~6 weeks; quota raise requested now because provider lead time is 2–4 weeks. Both decisions are cheap this month and incidents next quarter.

## Comparisons & trade-offs
| Resource | Saturation signal | Forecast basis | Typical action |
|---|---|---|---|
| CPU (latency-sensitive) | p95 peak utilisation, run queue | Traffic growth × cost/request | Scale, optimise hot path, cache |
| Memory | Heap/GC, OOM events | Working-set growth | Resize, fix leak/churn |
| Disk capacity | Days-to-full trend | Net GB/day growth | Archive, tier, expand, retention |
| DB connections/IOPS | Pool waiters, IOPS headroom | Query rate × cost | Pooling, replicas, instance class |
| Queue throughput | Consumer lag, age of oldest | Producer vs consumer rate | Add consumers, batch, shed |
| Third-party quota | % of quota at peak, throttles | Call growth | Raise quota early, cache, backoff |
| Cache memory | Eviction rate, hit ratio | Working-set size | Resize, TTL/eviction tuning |

## Failure modes & traps
- **Forecasting from averages** while peaks saturate; capacity is a peak phenomenon.
- **Watching utilisation without saturation** (queues/waits), missing the knee of the curve.
- **Ignoring step changes**: launches and marketing campaigns invalidate trend extrapolation.
- **No lead-time awareness**: alerting at 95% disk when expansion takes a week.
- **Forgetting quotas and counts** (API limits, IPs, partitions, file descriptors) that saturate as hard errors.
- **Headroom without failure maths**: 80% utilised across 3 AZs means one AZ loss overloads survivors.
- **Forecasts nobody owns or reviews**, decaying into dashboard decoration.

## Interview follow-ups
**Q: How much headroom is enough?** A: Enough to absorb peak growth during procurement lead time plus a failure domain loss, at latency targets. For latency-sensitive CPU that often means ≤60–70% at peak; the number comes from queueing behaviour and failure maths, not habit.

**Q: Linear or exponential growth models?** A: Fit both, show bands, and sanity-check against business drivers (user growth, launches). Short-horizon linear on peak usage is usually adequate; the alert threshold is days-to-full versus lead time.

**Q: How does load testing fit forecasting?** A: It measures true capacity per unit at SLO (max throughput before latency/error breach), grounding the denominator that utilisation percentages only approximate.

**Q: Which resources get forecast alerts?** A: Those with hard walls or long lead times: disk, quotas, DB storage/connections, certificate expiry, IP/partition counts. Elastic resources get saturation alerts and autoscaling instead.

**Q: Capacity versus cost tension — who wins?** A: Explicit policy: headroom targets per tier, reviewed with unit-cost data. Reliability buys insurance; FinOps prices it. Unpriced headroom grows, uninsured capacity pages.

## Cheat sheet
- Forecast peak saturation, not averages; alert on days-to-full vs lead time + margin.
- `days_to_full = (capacity − peak usage) / daily peak growth`; include seasonality and launch steps.
- Inventory hard walls: disk, quotas, connections, IOPS, IPs, descriptors, certs.
- Headroom sized for queueing knee + AZ/instance loss (N+1); load tests ground capacity/unit.
- Weekly capacity review with owners; headroom priced as insurance in unit-cost terms.

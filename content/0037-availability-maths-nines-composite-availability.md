---
title: Availability maths: nines, composite availability
group: 2 · Fundamentals
order: 37
---
# Availability maths: nines, composite availability

> 2.2 Performance concepts · Priority P0

## Definition

Availability is the fraction of time, or of requests, for which a system meets its service-level objective. It is quoted in "nines": 99.9% (three nines), 99.99% (four nines). Composite availability computes end-to-end availability from components: serial dependencies multiply, parallel redundancy combines via failure probabilities.

## Intuition

Nines convert vague reliability ambition into downtime budgets and architecture obligations. Each additional nine cuts allowed downtime tenfold and typically multiplies cost and complexity: three nines is achievable with multi-AZ redundancy and automated failover; four nines demands eliminating manual recovery and most single-region risks; five nines is a research-grade operational commitment few systems honestly meet. Quoting a target without its budget and mechanism is marketing.

## Diagram

```text
99.9%   ~43 min down/month    99.99%  ~4.3 min/month
99.95%  ~21.6 min/month       99.999% ~26 s/month
Serial:   A = A1 x A2 x A3     (0.999^3 ~ 99.7%)
Parallel: A = 1 - (1-A1)(1-A2) (redundancy buys nines, at cost)
```

## How it works / Formal theory

Downtime budgets:

```text
availability   downtime/month   downtime/year
99%            7.3 hours        3.65 days
99.9%          43.2 minutes     8.76 hours
99.95%         21.6 minutes     4.38 hours
99.99%         4.32 minutes     52.6 minutes
99.999%        26 seconds       5.26 minutes
```

Request-based SLIs are usually fairer than time-based: availability = successful requests ÷ total requests, where success includes latency bound (a 30 s response is a failure). Error budget = (1 − target) × requests; at 99.95% and 1B requests/month, budget = 500k failed requests.

Composite maths:

```text
serial (all must work):   A = A1 x A2 x ... x An
  0.999 x 0.999 x 0.999 = 0.99700  (99.7%: three 3-nine deps)
  10 deps at 99.95%     = 0.99501  (99.5%)
parallel (either works):  A = 1 - (1-A1)(1-A2)
  two independent 99.9% = 0.999999 (idealised; correlation erodes this)
```

Dependency budget allocation: to hit 99.95% end-to-end with five serial dependencies, each must average ~99.99% — or dependencies must be removed from the critical path (cache, queue, degrade gracefully). This arithmetic is the strongest argument for asynchronous decoupling and fallbacks.

Planned maintenance, partial degradation and regional scope must be defined in the SLI, or the number is incomparable. Availability also differs per operation: reads 99.99%, writes 99.95%, admin 99% is a legitimate tiering.

## Worked example (hypothetical)

Hypothetical checkout target 99.95% (21.6 min/month). Serial path: edge/LB 99.99%, app tier 99.99% (multi-AZ), DB 99.95% (auto-failover), payment provider 99.9%.

```text
composite = 0.9999 x 0.9999 x 0.9995 x 0.9990 = 0.99830  (99.83%)
budget blown by payment provider alone (43 min/month at 99.9%)
```

Fixes: remove payment from synchronous availability definition — accept order, queue payment with retries, confirm asynchronously (availability of order acceptance decouples from provider); add secondary provider; DB failover automation to 99.99%. New composite for order acceptance ≈ 0.9999³ ≈ 99.97%, inside target with margin. The maths forced an architecture change (async payment) that no amount of server tuning would achieve.

```text
sync payment:  A = 99.83%  (misses 99.95% target)
async + queue: A = 99.97%  (provider outage = delay, not failure)
```

## Comparisons & trade-offs

| Target | Typical architecture | Operational demand |
|---|---|---|
| 99% | Single region, backups | Business-hours response |
| 99.9% | Multi-AZ, auto-failover | On-call, runbooks |
| 99.95% | Multi-AZ+, dependency fallbacks | Error-budget discipline |
| 99.99% | Multi-region or equivalent | Automated everything, drills |
| 99.999% | Cell-based, extreme redundancy | Dedicated reliability org |

## Failure modes & traps

- **Multiplying wrong**: adding nines instead of multiplying probabilities.
- **Ignoring dependencies**: target exceeds what serial deps allow.
- **Time-based SLI hiding peak failure**: down 40 min at peak vs 3 a.m. are different events; request-based SLI captures it.
- **Correlation**: parallel replicas sharing AZ/deploy do not achieve idealised maths.
- **No latency in success definition**: slow responses counted as available.

## Interview follow-ups

**Q: Three dependencies at 99.9% — system availability?**
A: 0.999³ ≈ 99.7%, about 2.2 hours/month downtime.

**Q: How to beat dependency availability?**
A: Cache, queue, degrade, dual providers — remove them from the serial path.

**Q: Error budget exhausted — what changes?**
A: Freeze risky launches, prioritise reliability work until budget recovers.

**Q: 99.99% for an internal dashboard?**
A: Almost never worth it; match target to failure cost.

**Q: Availability vs durability in targets?**
A: Separate SLIs: responding successfully vs not losing acknowledged data.

## Deeper mechanics

Availability engineering turns these numbers into operating practice through service-level objectives and error budgets. An SLO such as 99.95% successful requests over a rolling 30 days creates a budget that product and engineering spend jointly: feature launches, risky migrations and experiments consume budget, while reliability work replenishes it. Burn-rate alerting pages when consumption threatens exhaustion before the window ends, replacing noisy threshold alerts on raw error counts. Dependency SLOs should be negotiated and monitored the same way, since composite maths shows a chain is only as strong as its serial links; where a provider cannot meet the needed level, architecture must decouple from it. Availability also interacts with latency and correctness SLIs — a fast wrong answer is not available in any sense users accept — so mature SLOs bundle success, latency and freshness per critical journey. In interviews, presenting the target, its downtime budget, the composite calculation and the budget policy demonstrates the full discipline rather than a lone percentage.

## Cheat sheet

- 99.9/99.95/99.99/99.999% ≈ 43.2 min / 21.6 min / 4.3 min / 26 s per month.
- Serial: multiply. Parallel: 1 − Π(1−Ai), independence required.
- Request-based SLI with latency bound; error budget = (1−target) × requests.
- Dependencies cap your availability; decouple async to beat them.
- Tier targets per operation by failure cost.

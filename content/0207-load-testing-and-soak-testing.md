---
title: Load testing and soak testing
group: 10 · Reliability & SRE
order: 207
---
# Load testing and soak testing

## Definition

Load testing measures system behaviour under controlled, realistic traffic volumes to find capacity limits, latency knees, and bottlenecks before production does. Soak testing sustains moderate load for hours or days to expose slow leaks — memory, file descriptors, connections, disk, log growth — that short tests miss. Together with stress testing beyond expected peak and spike testing for sudden surges, they convert capacity claims from estimates into measurements, provided the test traffic, data, and environment resemble production closely enough for results to transfer.

## Intuition

A system that handles a thousand requests per second for a minute may still die at that rate in hour six, as a connection leak or heap fragmentation accumulates. Short tests find cliffs; soak tests find rot. The other intuition is about realism: synthetic traffic that hits one cached endpoint with uniform keys measures your cache, not your system. Test design — key distribution, read/write mix, payload sizes, think time — is where validity is won or lost.

## Diagram

```
[Load generator] --ramp--> [System under test] --> [Latency/error knee]
[Soak: 60-80% for 8-72h] -> watch heap, FDs, connections, disk slope
```

## How it works / Formal theory

Define the question first: capacity at SLO (max rps with p99 under target), headroom verification (peak × 1.5 or × 2), bottleneck identification, or regression gate for releases. Model traffic from production logs: endpoint mix, parameter distributions, hot keys, authentication, payload sizes. Ramp gradually to find the knee where latency inflects — queueing theory says response time explodes as utilisation approaches 100%, so capacity is quoted at the SLO, not at collapse.

```
capacity_at_SLO = max rps with p99 ≤ target and error rate ≤ budget
headroom_factor = tested_capacity / forecast_peak   (target ≥ 1.5–2×)
soak: 60–80% of capacity for 8–72 h; watch heap, FDs, connections, disk slope
```

Environment fidelity is the perennial caveat: smaller staging, shared dependencies, and mocked third parties all shift results. Mitigations include production-like data volumes (index depth matters), testing in production with synthetic traffic slices and abort criteria, and shadowing real traffic to a candidate version. Load generators themselves must not be the bottleneck — distributed generators, connection reuse, and monitoring generator CPU are basic hygiene; coordinated omission (generators pausing when responses slow, under-reporting latency) is the classic measurement trap, addressed by open-loop generators that send at fixed rates regardless of responses.

Soak analysis watches slopes, not snapshots: memory that grows linearly without plateau, connection counts creeping, GC pause lengthening, disk filling from logs or temp files. Pass criteria are defined before the run, and results feed capacity planning units — rps per instance at SLO — closing the loop.

## Worked example

Hypothetical: a checkout service forecasts 8,000 rps peak for a sale. Load testing with production-mix traffic finds p99 stays under 400 ms to 11,000 rps, then inflects sharply as database connections saturate — capacity at SLO is 11,000 rps, only 1.4× forecast peak, below the 2× policy. Raising pool limits and adding a read replica moves the knee to 17,000 rps. A 24-hour soak at 9,000 rps then reveals heap growth of 200 MB/hour from a cache without eviction — invisible in the 30-minute load test, fatal in a three-day sale. Both findings, bought in testing, are cheaper than either in production.

Test data management is unglamorous and decisive: production-like volumes, skew, and cardinality determine whether indexes, caches, and query plans behave as they will live, while privacy rules require masking or synthesis that preserves those statistical properties. Results should be archived with code and configuration versions so capacity regressions between releases are visible as trends, not rediscovered as incidents. A release gate that fails when capacity at SLO drops by more than an agreed percentage catches performance regressions at their cheapest moment.

## Comparisons & trade-offs

| Option | Strengths | Costs / when it loses |
|---|---|---|
| Load test to SLO knee | Real capacity units for planning; finds bottlenecks | Short duration misses leaks; environment fidelity limits transfer |
| Stress beyond peak | Reveals failure shape: graceful or cascading collapse | Can damage shared staging dependencies; results are qualitative |
| Soak 8–72 h | Exposes leaks, fragmentation, log/disk growth | Slow feedback; ties up environments; needs slope analysis |
| Production traffic shadowing | Real mix, real data, real scale | Safety engineering required; side effects must be suppressed |

## Failure modes & traps

- Uniform synthetic keys hitting one cache entry, measuring cache speed while production has hot-key skew and cold misses.
- Closed-loop generators with coordinated omission, under-reporting latency exactly when the system struggles.
- Testing against tiny staging data where indexes fit in memory, then discovering production index depth in the incident.
- Quoting capacity at collapse point instead of at the latency SLO, planning a fleet that is technically up and practically unusable.
- Load generator saturating before the system, producing a bottleneck finding that belongs to the test harness.
- Soak test judged by final snapshot instead of growth slopes, missing the leak that kills on day three.

## Interview follow-ups

**Q1. Load vs stress vs soak?** Load finds capacity at SLO, stress finds failure shape beyond peak, soak finds time-dependent leaks at sustained moderate load.

**Q2. What is coordinated omission?** Generators that wait for responses before sending more under-sample slow periods, flattering latency; open-loop fixed-rate generation avoids it.

**Q3. How realistic must the environment be?** Data volume, endpoint mix, key skew, and dependency behaviour must approximate production or results mislead; shadow traffic is the gold standard.

**Q4. What does a soak test pass look like?** Flat slopes for heap, connections, FDs, and disk over the run at sustained load, with latency stable from hour one to the last.

## Cheat sheet

- Capacity quoted at latency SLO knee, never at collapse.
- Headroom factor = tested capacity / forecast peak; target 1.5–2×.
- Open-loop generators; watch coordinated omission.
- Soak 8–72 h at 60–80% capacity; judge growth slopes, not snapshots.
- Production-mix traffic: endpoint blend, hot keys, real payload sizes.

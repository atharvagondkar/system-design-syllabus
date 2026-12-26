---
title: Autoscaling: signals, lag, predictive scaling
group: 10 · Reliability & SRE
order: 206
---
# Autoscaling: signals, lag, predictive scaling

## Definition

Autoscaling automatically adjusts fleet size or allocated resources in response to demand signals, adding capacity when load rises and removing it when load falls. Its design centres on choosing signals that predict saturation (CPU, queue depth, request rate, custom metrics), accounting for scaling lag — detection, provisioning, warm-up — and using predictive or scheduled scaling for known patterns. Done well, it matches cost to diurnal demand and absorbs growth; done poorly, it oscillates, scales on the wrong signal, or arrives minutes after the spike that needed it.

## Intuition

Autoscaling is a thermostat with a slow furnace: by the time new capacity is warm, the temperature may have moved again. Reactive scaling on CPU alone is like heating based on yesterday's weather, because CPU saturates after queues already formed. The craft is picking leading indicators — queue depth, in-flight requests, scheduled events — and accepting that step-change spikes need headroom or pre-scaling, since no reactive loop outruns a flash crowd.

## Diagram

```
[Signal: queue/CPU/lag] --> [Autoscaler] --> [Add/remove instances]
        scaling lag = metric + decision + boot + warmup
        headroom must cover demand growth during lag
```

## How it works / Formal theory

Signals ranked by lead time: schedule/prediction (known peaks, campaigns), queue depth and backlog age for workers, requests per instance and in-flight concurrency for services, then CPU/memory as lagging confirmation. Target-tracking policies hold a metric near a setpoint; step policies react proportionally to breach size. Cooldowns and stabilisation windows prevent flapping — scale-out fast, scale-in slow, because premature removal during a lull between spikes is a classic self-inflicted wound.

```
scaling_lag = metric_delay + decision + provision + boot + warmup (often 2–10 min)
required_headroom ≈ demand_growth_rate × scaling_lag
workers_needed = backlog / (throughput_per_worker × target_drain_time)
```

Warm-up matters: new instances with cold caches, empty connection pools, and JIT compilation serve at partial capacity and can be crushed by full traffic share; load balancers should slow-start them. Predictive scaling fits historical patterns (daily/weekly seasonality) and pre-provisions; scheduled scaling handles launches and events a human knows about. Database and dependency capacity bound the benefit — autoscaling app servers into a saturated database converts a queue in one place into a thundering herd in another, so connection pools and downstream limits must scale or cap accordingly.

Guardrails: minimum capacity for AZ-loss survival, maximum capacity as a cost and blast-radius cap, alarms on scaling failures and quota exhaustion, and regular tests that scaling actually works — an autoscaler that has never scaled is a hypothesis.

## Worked example

Hypothetical: a worker fleet processes image jobs arriving at 100/minute overnight and 2,000/minute at midday. Scaling on CPU reacts after queues build; scaling on backlog age — oldest job waiting — triggers earlier. With each worker clearing 20 jobs/minute and a target drain time of 5 minutes, a backlog of 5,000 jobs needs 5,000/(20×5) = 50 workers. Provisioning plus warm-up takes 4 minutes, during which arrivals add 8,000 more jobs, so the policy also pre-scales on the known midday pattern. Scale-in uses a 15-minute stabilisation window to avoid shedding workers between bursts. The result: p95 job latency stays under 10 minutes without paying for midday capacity at 3 a.m.

Scaling signals need protection against their own feedback loops: a metric that rises because scaling is happening, or falls because new instances dilute it, can oscillate the fleet. Per-instance metrics should be evaluated with instance count in mind, and scale-out decisions should consider pending capacity already provisioning, not only current fleet size. Cost guardrails — maximum fleet size, budget alarms, and alerts when scaling runs at maximum for sustained periods — convert runaway automation from a billing surprise into a paged, deliberate decision.

## Comparisons & trade-offs

| Option | Strengths | Costs / when it loses |
|---|---|---|
| CPU target tracking | Simple, universally available signal | Lagging; CPU saturates after queues and latency already hurt |
| Queue depth / backlog age | Leading indicator for workers; directly user-relevant | Needs per-queue tuning; poison messages distort depth |
| Requests/concurrency per instance | Matches service saturation closely | Requires good instrumentation; heterogeneous instance sizes complicate |
| Predictive/scheduled scaling | Capacity warm before known peaks; no lag penalty | Forecast error wastes money or under-provisions; needs maintenance |

## Failure modes & traps

- Scaling on CPU for an I/O-bound service that saturates connections and queues long before CPU moves.
- No scale-in stabilisation, flapping fleet size and repeatedly cold-starting instances between bursts.
- Autoscaling app tier into a fixed database, moving the bottleneck and amplifying connection storms.
- New instances receiving full traffic with cold caches and pools, failing health checks and triggering more scaling.
- Maximum capacity set by an unexamined cloud quota, so scaling silently stops during the biggest spike.
- Minimum capacity below AZ-loss survival, so the autoscaler optimises cost by removing the redundancy policy.

## Interview follow-ups

**Q1. Which signal should drive scaling?** The most leading user-relevant one available: backlog age for workers, concurrency/requests per instance for services, CPU as confirmation rather than trigger.

**Q2. How do you handle flash spikes?** Headroom for the lag window, predictive/scheduled pre-scaling for known events, and load shedding for the truly unforeseeable step change.

**Q3. Why scale in slowly?** Demand lulls between bursts are common; premature removal forces cold starts into the next spike and causes oscillation.

**Q4. What bounds autoscaling benefit?** Downstream capacity — database, quotas, connection limits — plus provisioning lag and warm-up time.

## Cheat sheet

- scaling_lag = metric + decision + provision + boot + warmup; plan headroom for it.
- Leading signals: backlog age, concurrency; CPU is lagging confirmation.
- Scale out fast, scale in slow with stabilisation windows.
- Slow-start new instances; cold caches serve at partial capacity.
- Cap by downstream capacity and quotas; floor by AZ-loss survival.

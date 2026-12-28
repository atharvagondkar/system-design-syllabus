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

## Deep dive — derivations, edge cases and decision rules

Autoscaling is a control loop with delay, and delay plus gain produces oscillation. Total lag $L$ is metric scrape interval plus evaluation period plus provisioning plus boot plus warm-up; during $L$, demand keeps moving. If demand grows at rate $g$ requests/s per second, the fleet must already hold spare capacity of roughly $gL$ requests/s or latency absorbs the difference. That is the derivation behind pre-scaling: required headroom is not a fixed percentage but the integral of growth over the reaction time. For a target-tracking policy holding per-instance load at $x^*$, desired instances follow $N=\lceil \lambda/x^*\rceil$, but $\lambda$ is measured on the current fleet, so after scale-out the same total load spread over more instances drops the metric and can trigger immediate scale-in unless stabilisation windows exceed $L$. A useful stability condition is that the scale-in cooldown be several times $L$, while scale-out may react within one evaluation period, because the costs are asymmetric: surplus instances cost money linearly, deficit instances cost latency through the $1/(1-\rho)$ queueing curve.

$$H_{required} \approx gL, \qquad N(t+L) \ge \frac{\lambda(t)+gL}{\mu \rho_{max}}$$

Predictive scaling replaces $gL$ estimation with a forecast $\hat{\lambda}(t+L)$; its value is exactly the reduction in $H$ it permits, and its risk is forecast bias on the days that matter most — launches and incidents are precisely the non-seasonal days.

**Second example (hypothetical).** A checkout fleet serves 6,000 rps at peak, growing at 300 rps per minute during a flash sale, with $L=6$ minutes from metric to warm instance. Required spare capacity is $300\times 6=1{,}800$ rps, i.e. 30% headroom at the moment the sale starts, or pre-scaling 1,800 rps worth of instances ten minutes ahead. Sensitivity: if warm-up doubles $L$ to 12 minutes because caches must fill, required headroom doubles to 3,600 rps — reducing warm-up time is then worth as much as any forecast model. If growth halves to 150 rps/minute, reactive scaling with 15% headroom suffices and predictive scaling adds little. Note the asymmetry: halving $L$ and halving $g$ are interchangeable in the formula, so engineering effort should go to whichever is cheaper to halve.

Failure modes beyond flapping and cold starts: metric dilution, where adding instances lowers per-instance CPU while total queueing is unchanged, causing premature scale-in; scaling on a signal the fleet itself generates, such as retry-driven request rate, which turns an outage into a scale-out storm against a sick dependency; heterogeneous instance generations where new, faster instances report lower utilisation and distort target tracking; and scale-in terminating instances holding long-lived connections or in-flight jobs, converting a cost saving into client errors. Predictive models trained on last month also fail after a pricing change shifts the daily peak by two hours — the forecast is confidently wrong at exactly the wrong time.

Decision rules: if $gL$ exceeds about 20% of peak, then invest in scheduled or predictive pre-scaling because reactive control cannot mathematically keep up. If the workload is queue-based, then scale on backlog age rather than depth because age maps directly to user-visible latency and is invariant to job size mix. If scale-in has ever caused errors, then lengthen stabilisation and add connection draining before tuning thresholds, because termination behaviour, not the setpoint, is the defect. If a downstream dependency saturates before the fleet does, then cap maximum instances at the dependency's safe concurrency because extra instances only convert queueing into errors. If demand is diurnal and stable within 10%, then schedule capacity and keep reactive scaling as a safety net, because a calendar is a cheaper forecaster than a model.
 Treat scaling events themselves as telemetry: a fleet that scales out daily at the same hour is telling you the schedule is wrong, and a fleet that never scales in is telling you the minimum is set by fear rather than by the AZ-loss calculation.

### Sources
- [Kubernetes — Horizontal Pod Autoscaling](https://kubernetes.io/docs/tasks/run-application/horizontal-pod-autoscale/)
- [Amazon EC2 Auto Scaling — User Guide](https://docs.aws.amazon.com/autoscaling/ec2/userguide/what-is-amazon-ec2-auto-scaling.html)

## Cheat sheet

- scaling_lag = metric + decision + provision + boot + warmup; plan headroom for it.
- Leading signals: backlog age, concurrency; CPU is lagging confirmation.
- Scale out fast, scale in slow with stabilisation windows.
- Slow-start new instances; cold caches serve at partial capacity.
- Cap by downstream capacity and quotas; floor by AZ-loss survival.

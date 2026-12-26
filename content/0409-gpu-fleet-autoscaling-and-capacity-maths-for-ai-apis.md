---
title: GPU fleet autoscaling and capacity maths for AI APIs
group: 17 · Latest AI systems design
order: 409
---
# GPU fleet autoscaling and capacity maths for AI APIs

## Definition
GPU fleet capacity planning and autoscaling for AI APIs means sizing and dynamically adjusting GPU replica counts so token demand is served within latency SLOs at acceptable cost. Capacity maths converts demand (requests, input/output token rates, concurrency, length mix) into GPUs via measured per-GPU throughput at SLO; autoscaling adjusts replicas on leading signals despite slow GPU startup (model loading takes minutes), scarcity, and cost.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| demand forecast    |     | GPU fleet          |     | serving replicas   |
|                    | --> | autoscaler         | --> |                    |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- cost per token ----+
```

## Intuition
Web autoscaling reacts in seconds; GPU autoscaling reacts in minutes on scarce, expensive hardware. By the time a new replica loads a 70B model, the traffic spike may be over — or the queue may have melted down. So AI capacity is mostly forecasting, headroom policy and admission control, with autoscaling as the slow outer loop and queueing/prioritisation as the fast inner loop.

## How it works / Formal theory
Demand model: peak requests/sec, input tokens/request distribution, output tokens/request, prefix-cache hit fraction, concurrency implied by Little's law (L = λW). Supply model: measured per-replica sustainable prefill tokens/sec and decode tokens/sec at TTFT/TPOT SLOs for that mix — never vendor headline numbers.

```
prefill_load = req/s * avg_input_tokens * (1 - hit_fraction)
decode_load  = req/s * avg_output_tokens
replicas >= max(prefill_load / prefill_tok_s_per_replica,
                decode_load  / decode_tok_s_per_replica,
                concurrency  / max_concurrent_per_replica)
fleet = replicas * headroom(1.3-2x by burstiness) + failure/AZ redundancy
```

Autoscaling signals: queue wait time and waiting requests (leading), KV-cache pressure and preemptions, tokens/sec utilisation vs measured ceiling; GPU utilisation alone is a lagging, misleading signal. Scale-up triggers must anticipate: time-of-day forecasts, scheduled events, rate of queue growth. Scale-down must be conservative: draining replicas with in-flight long generations, keeping warm pool for spikes, respecting spot/preemptible capacity risks.

Admission control and load shedding protect SLOs when demand exceeds fleet: priority queues (interactive over batch), per-tenant rate limits in tokens (not just requests — token-based limits match cost physics), graceful degradation (smaller model route, shorter max output, cached responses), and honest 429/queue-position responses over silent timeouts.

Economics: cost per million tokens and per successful task by route; reserved vs on-demand vs spot mix; multi-region capacity where data rules allow; model routing (small model for easy traffic) as capacity multiplier. Cold-start optimisation: weight caching on node, fast loading (parallel shard load, streaming), pre-warmed pools for predictable peaks.

## Worked example
Hypothetical: an AI API peaks at 120 req/s, avg 2,400 input tokens (55% prefix-cached), 450 output tokens. Prefill load = 120×2,400×0.45 ≈ 130k tok/s; decode load = 54k tok/s. Measured per replica (2-GPU TP) at SLO: prefill 28k tok/s, decode 9k tok/s. Replicas needed: prefill 4.6, decode 6.0 → 6 replicas; headroom 1.5x for burstiness → 9; plus one AZ redundancy → 10 replicas (20 GPUs) at peak, scaling to 4 overnight. Autoscaler: forecast-based pre-scaling for morning ramp, queue-wait trigger for unplanned spikes, 15-minute scale-down cooldown, warm pool of 2. Token-based tenant rate limits prevent one customer consuming the fleet; batch jobs route to a separate spot-backed pool with preemption-tolerant retries. Cost per successful task tracked weekly against routing changes.

Forecasting discipline separates calm fleets from firefighting: maintain demand forecasts by route with known-event calendars (launches, marketing pushes, customer onboarding), review forecast error weekly, and tie reserved-capacity purchases to forecast confidence. GPU scarcity planning — multi-cloud or multi-region options, model-size fallback tiers, queue-based degradation — should be rehearsed before a provider capacity crunch, because negotiating capacity during an incident rarely succeeds.

## Comparisons & trade-offs
| Strategy | Responsiveness | Cost | Risk |
|---|---|---|---|
| Fixed peak fleet | Instant | Highest | Idle off-peak |
| Forecast pre-scaling | Good for diurnal | Medium | Forecast error |
| Reactive queue-based | Minutes lag | Lower | Spike meltdown |
| Spot/preemptible pool | Variable | Lowest | Preemption, scarcity |
| Admission control/degradation | Instant protection | Low | User-visible limits |
| Model routing to small models | Instant capacity gain | Lower | Quality per segment |

## Failure modes & traps
- Sizing from average load or vendor tokens/sec instead of peak mix at SLO.
- Autoscaling on GPU utilisation, reacting after queues already exploded.
- Request-based rate limits while cost is token-driven; one long-context tenant drains the fleet.
- Scale-down flapping killing replicas mid-generation; no draining/cooldown.
- Ignoring cold-start time in scale-up maths; capacity arrives after the incident.
- No headroom for AZ/node failure; fleet sized exactly to peak is an outage plan.

## Interview follow-ups
**Q: Capacity maths walkthrough?** A: Demand in prefill/decode token rates adjusted for cache hits; supply measured per replica at SLO; replicas from the binding constraint; headroom and redundancy on top.
**Q: Autoscaling signals?** A: Queue wait, waiting requests, KV pressure, token-rate vs ceiling; forecast pre-scaling for known ramps.
**Q: Spike beyond fleet?** A: Admission control, priority queues, token rate limits, degradation routes, honest backpressure.
**Q: Spot GPUs for serving?** A: Batch/async pools yes with retry design; interactive pools need reserved/on-demand base.
**Q: Cost optimisation levers?** A: Prefix caching, model routing, quantisation, batching efficiency, reserved mix, scale-to-zero for dev.

## Cheat sheet
- Size from token rates (prefill net of cache hits, decode) vs measured per-replica throughput at SLO.
- Little's law for concurrency; headroom 1.3–2x by burstiness plus failure redundancy.
- Autoscale on queue/KV/token signals with forecast pre-scaling; cold starts take minutes.
- Token-based rate limits, priority queues, degradation routes protect SLOs.
- Track cost per successful task; routing and caching are capacity multipliers.

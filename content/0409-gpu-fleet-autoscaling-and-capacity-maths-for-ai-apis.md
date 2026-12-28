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

## Deep dive — derivations, edge cases and decision rules

### Queueing sets headroom, not averages
Capacity at an SLO is a queueing statement. If utilisation is $\rho=\lambda/\mu$ for arrival rate $\lambda$ and service rate $\mu$, simple $M/M/1$ intuition gives mean waiting proportional to $\rho/(1-\rho)$. Moving from $\rho=0.7$ to $0.9$ multiplies that factor from $2.33$ to $9$, nearly $4\times$, before token-length variance worsens it. GPU serving is not literally $M/M/1$, because continuous batching raises $\mu$ with concurrency until KV memory or decode bandwidth saturates, but the cliff shape remains: the last $15\%$ of utilisation is bought with disproportionate tail latency.

$$
\rho=\frac{\lambda}{\mu_{SLO}},\qquad
W_q\propto\frac{\rho}{1-\rho},\qquad
N=\left\lceil\frac{\lambda_{peak}}{\mu_{SLO}\rho_{target}}\right\rceil
$$

Cold start enters as missing capacity over time. If replicas take $6$ minutes to load and demand grows $4\%$ per minute, demand at readiness is $1.04^6\approx1.265$ times demand at trigger. An autoscaler that triggers exactly at saturation is therefore $26.5\%$ late for that ramp, regardless of metric quality.

### A second example: document summarisation API
Hypothetical: peak demand is $55$ requests/s, each with $6{,}000$ input tokens, $35\%$ prefix reuse, and $700$ output tokens. Net prefill load is $55\times6000\times0.65=214{,}500$ tokens/s; decode load is $38{,}500$ tokens/s. A measured replica sustains $42{,}000$ prefill and $7{,}500$ decode tokens/s at SLO, so decode binds: $38{,}500/7{,}500=5.13$ replicas. At target utilisation $0.75$, provision $\lceil5.13/0.75\rceil=7$ replicas, plus one for node loss gives $8$. Sensitivity: if output length rises to $1{,}100$ tokens because customers request detailed summaries, decode load becomes $60{,}500$ tokens/s and replicas needed at the same utilisation rise to $11$ before redundancy, a $57\%$ fleet increase from a product-default change. If prefix reuse improves to $70\%$, prefill falls to $99{,}000$ tokens/s but fleet size barely moves, because decode was binding; caching investment should then target latency or cost, not replica count. If peak is only $12$ minutes daily, prewarming for $30$ minutes may beat holding $8$ replicas all day by roughly the ratio of warm hours.

Spot capacity changes failure maths: with independent hourly preemption probability $p=0.05$ per replica and $8$ replicas, probability of at least one loss in an hour is $1-0.95^8\approx34\%$, so draining and replacement must be routine, not exceptional.

### Edge cases
Long-context tenants create KV-memory exhaustion before token-rate saturation. Autoscaling metrics averaged over five minutes hide $90$-second bursts. Scale-down during long generations either kills work or waits so long that savings vanish. Multi-region failover can violate data-residency rules precisely when invoked. Reserved capacity purchased for one model size strands when routing shifts traffic to a smaller model.

### Decision rules
If forecast ramp over cold-start time exceeds $15\%$, then pre-scale from forecast rather than queue signals alone. If p95 queue wait exceeds $20\%$ of TTFT SLO for three consecutive minutes, then add capacity and enable admission control simultaneously. If decode binds and output length is product-controlled, then cap default output before buying GPUs. If spot preemption would breach SLO more than once weekly, then restrict spot to batch or overflow. If utilisation target above $0.85$ is proposed, then require measured tail-latency evidence at production length mix.

Forecast error should be budgeted explicitly. Track predicted versus actual token demand by route and hour; if mean absolute error exceeds $20\%$ for morning ramps, headroom policy rather than autoscaler tuning is the problem. Reserved capacity purchases should follow forecast confidence: reserve the predictable base, use on-demand for weekly variation, and reserve spot for deferrable work. Admission control needs product-approved degradation tiers defined before incidents, including which tenants keep interactive latency, which batch jobs pause, and what error clients receive. Rehearse provider capacity denial quarterly by simulating one region unavailable; discovering residency or quota blockers during a real shortage leaves only queueing and apology.

Weekly capacity reviews should compare forecast, queue delay, preemptions, and cost per successful task together, because optimising any one metric alone usually transfers pain elsewhere in the system.

### Sources
- [Kubernetes Horizontal Pod Autoscaling](https://kubernetes.io/docs/tasks/run-application/horizontal-pod-autoscale/)
- [Amazon EC2 Auto Scaling documentation](https://docs.aws.amazon.com/autoscaling/ec2/userguide/what-is-amazon-ec2-auto-scaling.html)

## Cheat sheet
- Size from token rates (prefill net of cache hits, decode) vs measured per-replica throughput at SLO.
- Little's law for concurrency; headroom 1.3–2x by burstiness plus failure redundancy.
- Autoscale on queue/KV/token signals with forecast pre-scaling; cold starts take minutes.
- Token-based rate limits, priority queues, degradation routes protect SLOs.
- Track cost per successful task; routing and caching are capacity multipliers.

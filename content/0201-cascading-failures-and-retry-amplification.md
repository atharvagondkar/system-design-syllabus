---
title: Cascading failures and retry amplification
group: 10 · Reliability & SRE
order: 201
---
# Cascading failures and retry amplification

## Definition

A cascading failure is a fault that propagates and amplifies through a system: one component slows or fails, its callers queue, retry, and time out, consuming their own resources until they fail their callers in turn. Retry amplification is the sharpest mechanism — each layer retrying a failing dependency multiplies request volume geometrically, so a struggling service receives many times its normal load precisely when it can least handle it. Cascades turn a single-instance or single-dependency problem into a system-wide outage, and most large outages are cascades rather than initial faults.

## Intuition

Traffic jams are the everyday model: one stalled car makes drivers brake, brake lights make the next drivers brake harder, and the jam outlives the stall. Retries are drivers honking and swerving into side streets, flooding them too. The system-level lesson is that local recovery behaviour — retry, queue, wait — is globally destructive when everyone does it at once against a shared bottleneck. Stability requires deliberately giving up: fail fast, shed load, and cap total retry work.

## Diagram

```
[Client] -retry-> [Service A] -retry-> [Service B] -retry-> [DB]
  attempts multiply: (1+r)^layers; slow dependency -> queue pile-up
  defences: timeouts, backoff+jitter, retry budget, circuit breaker
```

## How it works / Formal theory

The arithmetic is unforgiving. If a client retries 3 times, its gateway retries 3 times, and the service retries its database call 3 times, one user request can become 27 backend attempts. With timeouts misaligned — caller waits 2 s, callee needs 5 s under load — every attempt is abandoned yet still consumes server work, so useful throughput collapses while offered load explodes. Queueing makes it worse: by Little's law, as latency rises, in-flight requests accumulate, exhausting thread and connection pools, which raises latency further. This positive feedback is metastable failure: even after the trigger clears, retry and queue load keeps the system down.

```
attempts = Π (1 + retries_at_each_layer)     3 layers × 3 retries → up to 64×
in_flight = arrival_rate × latency           (Little's law)
retry budget: retries ≤ 10–20% of original requests in a window
```

Defences compose: exponential backoff with full jitter spreads retries in time; retry budgets cap total retry volume per client; circuit breakers stop calls to a failing dependency entirely for a cooldown; bulkheads isolate thread/connection pools per dependency so one slow callee cannot starve others; load shedding and admission control reject excess work early with fast 503s; deadlines propagate so downstream work stops when the caller has already given up. Only idempotent operations retry safely, and retries should be owned by one layer — usually the client closest to the user with the full deadline picture — not every layer independently.

Capacity headroom is the quiet defence: a fleet at 95% utilisation has no slack to absorb a peer's failure, so one AZ loss cascades. Utilisation targets, autoscaling speed, and graceful degradation tiers determine whether a fault stays local.

## Worked example

Hypothetical: a database slows from 5 ms to 500 ms per query during a failover. An API tier with 200 threads per instance now holds each request 100× longer, so effective capacity collapses; load balancer health checks fail, instances are removed, and remaining instances take more load — classic cascade. Clients retry twice, the gateway retries twice, tripling then tripling again: the database, mid-failover, receives roughly nine times normal query volume from retries of requests whose callers already timed out. With a retry budget of 10%, circuit breakers opening within seconds, and deadline propagation cancelling abandoned queries, the same failover is a 40-second blip instead of a 40-minute outage.

## Comparisons & trade-offs

| Option | Strengths | Costs / when it loses |
|---|---|---|
| Unbounded retries everywhere | Masks transient blips in quiet times | Geometric amplification against a failing dependency; metastable collapse |
| Backoff + jitter + retry budget | Retries help without flooding; bounded extra load | Slightly higher visible error rate during real outages — by design |
| Circuit breakers + bulkheads | Isolates failure domain; fast fail preserves callers | Threshold tuning; half-open probes must be gentle |
| Load shedding / admission control | Protects core traffic; rejects excess cheaply at edge | Some users get 503s who might have succeeded; needs priority classes |

## Failure modes & traps

- Retries at every layer multiplying attempts geometrically against the one component that is already failing.
- Caller timeout shorter than callee latency under load, generating abandoned work that consumes capacity and serves nobody.
- Shared thread/connection pools letting one slow dependency starve calls to healthy dependencies.
- Health checks that remove slow-but-alive instances, concentrating load on survivors until they fall too.
- No deadline propagation, so downstream services keep computing answers nobody is waiting for.
- Running fleets at 95% utilisation, leaving no headroom to absorb a peer or AZ failure without cascading.

## Interview follow-ups

**Q1. What is metastable failure?** A state where retry/queue load sustains the outage after the original trigger clears; recovery requires shedding load below the tipping point, not just fixing the trigger.

**Q2. Who should own retries?** One layer, ideally the edge client with the deadline; inner layers fail fast so attempts do not multiply across hops.

**Q3. How do retry budgets work?** Cap retries as a fraction (e.g. 10–20%) of recent original requests; when the budget empties, fail fast instead of retrying.

**Q4. Why do health checks worsen cascades?** Removing slow instances concentrates load on fewer survivors, pushing them over the edge in sequence.

## Cheat sheet

- attempts multiply across retrying layers: 3 retries at 3 layers = (1+3)^3 = up to 64× load.
- Backoff with full jitter + retry budget ≤10–20% of originals.
- Circuit breakers, bulkheads, load shedding, deadline propagation compose.
- Little's law: latency ↑ → in-flight ↑ → pools exhaust → latency ↑ (positive feedback).
- Headroom is a cascade defence; 95% utilisation cannot absorb a peer loss.

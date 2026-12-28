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

## Deep dive — derivations, edge cases and decision rules

Retry amplification is geometric, but the metastable-failure threshold is where the interesting derivation lives. Model offered load as original demand $D$ plus retry load $R$, and suppose the system completes work at capacity $C$ when healthy. A trigger — a slow dependency, a lost AZ — temporarily cuts capacity or inflates latency, causing timeouts; clients retry, so offered load becomes $D + R$ with $R$ proportional to failure rate. If $D + R > C$ even after the trigger clears, queues never drain, timeouts persist, and retries keep regenerating the overload: the system has two stable states, healthy and collapsed, at the same original demand. Recovery requires pushing offered load below the tipping point by shedding or disabling retries, not merely fixing the trigger. Little's law, $L = \lambda W$, explains the resource side: as latency $W$ rises tenfold at fixed arrival rate $\lambda$, in-flight requests $L$ rise tenfold until thread pools, connection pools, or memory cap them, after which queueing delay itself becomes the latency.

$$
attempts = \prod_{layers} (1 + r_i), \qquad
L = \lambda W, \qquad
\text{metastable if } D + R(failure) > C \text{ after trigger clears}
$$

Timeout budgets compose similarly: a caller with deadline $T$ calling three dependencies sequentially, each allowed $T$, can wait $3T$; deadlines must be propagated as remaining budget and subdivided. Backoff with full jitter spreads retry instants uniformly over $[0, \min(cap, base \cdot 2^{attempt})]$, which decorrelates clients that failed together — without jitter, synchronised retries recreate the spike that caused the failure, a self-inflicted thundering herd on a timer.

**Second hypothetical example.** Hypothetical: a checkout service normally receives 2,000 requests/s against capacity 3,000/s. A database failover causes 50% timeouts for one minute; clients retry up to twice, gateways retry once. Worst-case attempts multiply by $(1+2)(1+1)=6$, offering up to 12,000 attempts/s to a system whose healthy capacity is 3,000/s. Even after the database recovers, queued retries keep offered load above capacity, so timeouts continue — metastability. Sensitivity: with a retry budget capping retries at 10% of originals, offered load caps near 2,200/s, below capacity, and the system drains. If original demand instead doubles to 4,000/s during a sale, it exceeds capacity with no retries at all, and no retry policy saves it; admission control or scaling must. If capacity headroom halves so $C=2{,}400$/s, a retry budget of 20% already threatens the tipping point, showing budgets should scale with headroom, not convention.

Additional edge cases: retries of non-idempotent operations creating duplicate orders or payments, where amplification is a correctness bug, not just load; health-check traffic itself overwhelming a recovering instance the moment it rejoins; autoscalers adding instances that all hammer a shared database, scaling the wrong tier; cache stampedes after TTL expiry synchronised by the outage; and client SDKs with default retry settings nobody chose, multiplying attempts invisibly. Cascades also travel through shared resources that diagrams omit: DNS resolvers, connection pools to a config service, logging pipelines filling disks, and a single NAT gateway's port table. Slow failure is more dangerous than hard failure because it holds resources while appearing alive to load balancers.

Decision rules: if multiple layers retry, then remove retries from all but one layer, because attempts multiply across hops. If headroom is thin, then set retry budgets as a small fraction of originals and enforce them client-side, because the metastable threshold is near. If a dependency's latency exceeds caller deadlines, then open a circuit breaker and fail fast, because abandoned work still consumes the dependency. If queues grow while completions fall, then shed load aggressively below the tipping point, because partial shedding inside the metastable region does not recover. If an operation is not idempotent, then never retry it without an idempotency key, because duplication outlives the outage.

### Sources

- [Google SRE Book: addressing cascading failures](https://sre.google/sre-book/addressing-cascading-failures/)
- [Amazon Builders Library: timeouts, retries and backoff with jitter](https://aws.amazon.com/builders-library/timeouts-retries-and-backoff-with-jitter/)

## Cheat sheet

- attempts multiply across retrying layers: 3 retries at 3 layers = (1+3)^3 = up to 64× load.
- Backoff with full jitter + retry budget ≤10–20% of originals.
- Circuit breakers, bulkheads, load shedding, deadline propagation compose.
- Little's law: latency ↑ → in-flight ↑ → pools exhaust → latency ↑ (positive feedback).
- Headroom is a cascade defence; 95% utilisation cannot absorb a peer loss.

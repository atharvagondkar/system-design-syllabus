---
title: Bulkheads and isolation of thread/connection pools
group: 3 · Load balancing & traffic
order: 59
---

# Bulkheads and isolation of thread/connection pools

## Definition

Bulkheads partition resources — thread pools, connection pools, queues, CPU/memory quotas — so that failure or saturation in one dependency or tenant cannot consume everything and starve unrelated work. The name comes from ship compartments that flood independently. In service design, each downstream dependency (or class of work) gets its own bounded pool with its own queue and timeouts, converting unbounded cascading failure into bounded, localised degradation.

## Intuition

On a ship, watertight bulkheads mean one breached compartment floods while the rest stays afloat. In a service with one shared thread pool, a single hanging dependency is a breach with no compartments: its waiting threads fill the pool, and requests needing healthy dependencies queue behind them until everything times out. Separate pools per dependency mean the hanging dependency exhausts only its own compartment; the rest of the ship sails on, degraded in one feature rather than sunk.

## Diagram

```text
Service
  +-- Pool A (threads+conns) --> Payments API (slow)
  +-- Pool B (threads+conns) --> Recommendations (slow)
  +-- Pool C (threads+conns) --> Core DB (protected)
One dependency saturates only its pool; core path keeps capacity.
```

## How it works / Formal theory

Sizing pools is Little's Law plus policy: threads needed ≈ arrival rate × latency for that dependency, with headroom, but capped so the sum of caps fits the machine. A dependency called 500 times/s at 100 ms average needs about 50 concurrent slots; giving it 60 with a small queue bounds its blast radius, while a critical dependency gets a larger, protected share. Queues in front of pools must be bounded and short: a long queue converts overload into latency, and requests that wait longer than their deadline are wasted work. Rejecting fast when a bulkhead is full (with a fallback) is the point — it is load shedding scoped per dependency.

Bulkheads apply beyond threads: separate connection pools per database/dependency so one slow database cannot exhaust connections to another; per-tenant concurrency limits so one tenant's batch job cannot starve interactive users; CPU isolation via separate processes/containers for noisy workloads (report generation versus request serving); memory limits per request class. Kubernetes resource requests/limits, cgroups, and separate node pools are bulkheads at infrastructure level; cell architecture is bulkheads at fleet level. The pattern recurses at every scale.

Costs are real: partitioned capacity is less statistically efficient than shared capacity — idle threads in one pool cannot help a burst in another — so pools sized for peak waste resources, and too many small pools fragment capacity and complicate tuning. The design balance is to bulkhead around failure domains that actually matter (critical vs non-critical, per-dependency, per-tenant class) rather than every call site, and to monitor pool saturation/queue wait as leading indicators. Combined with circuit breakers (stop calling) and timeouts (bound waiting), bulkheads (bound concurrency) complete the trio of caller-side protection.

```text
pool_size ≈ arrival_rate x avg_latency x headroom, capped per dependency
blast radius without bulkheads = whole pool; with = one compartment
queue bound: max_wait << deadline, else reject fast with fallback
```

```text
Shared pool: [slow dep threads........] ─▶ healthy work starves
Bulkheads:   [dep A pool][dep B pool][core pool] ─▶ A saturates, B and core unaffected
```

## Worked example

Hypothetical: an API service has 300 threads. It calls a recommendations dependency (non-critical, 800 calls/s, normally 50 ms) and a pricing dependency (critical, 800 calls/s, 30 ms). Recommendations degrades to 3 s latency. In a shared pool, recommendations calls occupy threads at 800 × 3 = 2,400 thread-seconds/s demand against 300 threads; within a second the pool is full of waiting recommendation calls and pricing requests time out in queue — a non-critical feature has taken down checkout. With bulkheads — 60 threads for recommendations, 120 reserved for pricing/core — recommendations saturates its 60, excess calls fail fast to a fallback (popular items), and pricing continues at normal latency. The cost: 60 threads idle-ish in normal times at 800 × 0.05 = 40 busy, a modest insurance premium.

## Comparisons & trade-offs

| Resource | Bulkhead mechanism | Failure contained | Cost |
|---|---|---|---|
| Threads | Per-dependency pools, bounded queues | Hanging dependency | Idle capacity, tuning |
| Connections | Per-DB/dependency pool caps | Slow database | More pools to size |
| Tenants | Per-tenant concurrency limits | Noisy neighbour | Fairness policy needed |
| CPU/memory | Containers, cgroups, node pools | Runaway workload | Fragmentation |
| Fleet | Cells/shards with own capacity | Regional/AZ failure | Duplicated capacity |

## Failure modes & traps

- One shared pool for everything, discovered only when a non-critical dependency hangs and takes the service with it.
- Bulkhead queues so long that requests expire in queue; bounded queues with fast rejection are essential.
- Pool sizes copied from defaults (e.g., 200 threads for everything) instead of derived from rate × latency per dependency.
- Bulkheading every call site into dozens of tiny pools that fragment capacity and cannot absorb normal variance.
- No fallback when a bulkhead rejects, turning contained degradation into user-facing errors for non-critical features.

## Interview follow-ups

**Q: Bulkhead or circuit breaker — which first?**

Both, they bound different things: bulkheads bound concurrency consumed, breakers stop calls to a failing dependency, timeouts bound waiting. Bulkheads protect even before failure is detected.

**Q: How do you size a dependency pool?**

Rate × latency (Little's Law) plus headroom for variance, capped by the dependency's criticality share of total capacity. Validate under load test with the dependency artificially slowed.

**Q: What queue length in front of a pool?**

Short — enough to absorb micro-bursts, far less than deadline/latency. If queue wait would exceed the caller's budget, rejecting immediately is strictly better.

**Q: How do bulkheads help multi-tenancy?**

Per-tenant or per-tier concurrency caps stop one tenant's burst from consuming shared capacity, enforcing fairness at the resource level rather than only request counts.

**Q: When is shared capacity better than bulkheads?**

When workloads are homogeneous and failure domains identical, statistical multiplexing wins. Bulkhead around genuine failure/criticality boundaries, not uniformly.

## Cheat sheet

- Bulkheads bound blast radius per dependency/tenant/resource class.
- Size pools by Little's Law (rate × latency) with criticality caps.
- Bounded short queues; reject fast with fallback when full.
- Threads, connections, CPU, tenants, cells — the pattern recurses.
- Trade-off: less statistical efficiency for failure isolation.

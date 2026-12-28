---
title: Non-functional requirements: scale, latency, consistency, availability targets
group: 1 · Interview method & communication
order: 2
---
# Non-functional requirements: scale, latency, consistency, availability targets

> 1.1 Framing the problem · Priority P0

## Definition

A non-functional requirement is a measurable bound on a system's behaviour under a stated workload: throughput (requests/second), latency distribution (p50/p95/p99), availability (fraction of successful requests or time), consistency model per operation, durability (probability of data loss), and cost. "Scalable and fast" is an aspiration; "30,000 read QPS, p99 < 200 ms, 99.95% availability, read-your-writes for the author, stale-by-60s acceptable for followers" is a specification an architecture can be checked against.

## Intuition

NFRs are the forces that bend an architecture. The same functional spec — store and fetch posts — yields a single Postgres instance at 100 QPS, a cached read-replica fleet at 50,000 QPS, and a multi-region eventually-consistent store at 50,000 QPS with a 99.99% target and users on three continents. If your design would be unchanged when the numbers move 100x, the numbers were decoration.

## Diagram

```text
                 NFR targets (per operation)
        +----------------+----------------+----------------+
        v                v                v                v
   Throughput        p99 latency     Availability     Consistency
   (peak QPS)        (budget/hop)    (error budget)   (per entity)
        |                |                |                |
        v                v                v                v
   fleet size       cache / region   replicas/failover  quorum / async
        +----------------+----------------+----------------+
                         |
                         v
              Cost ceiling checks every choice
```

## How it works / Formal theory

State four families, each with units:

```text
Scale:        DAU, avg/peak QPS (read vs write separately), data volume, growth
Latency:      p50 and p99 per operation, measured client-side, incl. network
Availability: target nines + error budget; what counts as "down" (5xx? slow?)
Consistency:  strong / read-your-writes / monotonic reads / eventual, per operation
Durability:   RPO (max data-loss window), backup/restore, replication factor
```

Availability budgets make targets concrete:

```text
99.9%   -> 43.2 min downtime/month     99.95% -> 21.6 min/month
99.99%  -> 4.32 min/month              99.999% -> 26 s/month
error budget = (1 - target) x total requests   (request-based SLI)
```

Composite availability multiplies for serial dependencies:

```text
A_total = A1 x A2 x A3     0.999^3 = 0.997  (three "three-nines" deps = 99.7%)
```

Latency budgets decompose additively across hops, which is how you catch impossible targets: a 100 ms p99 budget cannot contain two cross-region calls at 80 ms RTT each, whatever the code quality.

```text
p99_total <= DNS + TLS + LB + app + cache/DB + serialisation + client render
```

Throughput and latency connect through Little's Law, `concurrency = QPS × latency_seconds`: 30,000 QPS at 100 ms mean latency means ≈3,000 requests in flight, which sizes connection pools and thread counts.

## Worked example (hypothetical)

Hypothetical photo-sharing service: 50M DAU, each views 100 photos/day and uploads 0.2/day.

```text
reads  = 50M x 100 / 86,400  = ~58,000 QPS avg, ~175,000 peak (3x)
writes = 50M x 0.2 / 86,400  = ~116 uploads/s avg
storage= 10M uploads/day x 2 MB = 20 TB/day ingress (before derivatives)
```

NFRs: feed p99 < 300 ms (CDN-served thumbnails), upload accepted p99 < 2 s with async processing, availability 99.95% for reads, 99.9% for uploads, follower counts eventual, own uploads read-your-writes. Consequences: reads need a CDN plus cache tier (a database cannot serve 175k image QPS); writes are small enough for one primary with replicas; async pipelines absorb processing spikes. Notice each NFR maps to a component; that mapping is the answer's spine.

```text
upload -> API -> object storage -> queue -> resize workers -> CDN
view   -> CDN edge cache --miss--> origin (object storage) 
feed   -> API -> cache -> DB replicas
```

## Comparisons & trade-offs

| Tightening this NFR | Buys | Costs |
|---|---|---|
| p99 500 ms → 100 ms | User-perceived speed | Edge caching, denormalisation, less fan-out |
| 99.9% → 99.99% | 10x less downtime | Multi-AZ/region, automated failover, on-call |
| Eventual → strong consistency | Simpler client logic | Coordination latency, lower availability in partitions |
| Durability RPO 1 h → 0 | No acknowledged-write loss | Synchronous replication, write latency |
| Cost cap halved | Margin | Colder storage tiers, smaller cache, batching |

## Failure modes & traps

- **Averages instead of percentiles**: mean latency hides the tail users actually feel; always quote p95/p99.
- **Nines without a definition**: 99.99% of what — requests, minutes, which endpoints, excluding planned maintenance?
- **Impossible conjunctions**: strong consistency + multi-region active-active + 20 ms writes violates round-trip physics.
- **Scale without peak factor**: designing for average QPS guarantees failure at the daily peak, let alone a launch spike.
- **Ignoring growth and retention**: 20 TB/day is 7.3 PB/year; retention policy is an NFR with a bill attached.

## Interview follow-ups

**Q: How do you pick a latency target if none is given?**
A: Anchor on user perception: <100 ms feels instant, ~300 ms acceptable for feeds, >1 s needs progress UI. State p99, not mean.

**Q: Is 99.99% availability always better?**
A: No — each nine roughly multiplies engineering and operational cost. Match it to failure cost: payments justify it, internal dashboards rarely do.

**Q: Where does consistency actually need to be strong?**
A: Where invariant violations cost money or safety: balances, inventory, seat booking. Counts, feeds and presence tolerate staleness.

**Q: Read QPS is 100x write QPS. What changes?**
A: Cache aggressively, replicate reads, denormalise on write; write path can afford expensive fan-out because it is rare.

**Q: How do NFRs interact with cost?**
A: Express as cost per 1,000 requests or per DAU/month; a design 3x over budget is a failed design even if correct.

## Deep dive — derivations, edge cases and decision rules

### Error budgets, quorum latency and why nines multiply

Availability targets become engineering only after conversion into an error budget over a window. For target $A$ and $N$ valid requests in 30 days, permitted failures are $(1-A)N$; at $N = 10^9$ and $A = 0.9995$, that is $500{,}000$ failed requests, which sounds generous until a single bad deploy burns $50{,}000$ per minute and exhausts the month in ten minutes. Burn rate, not the percentage, is the operational quantity: budget consumed per hour divided by the sustainable hourly rate tells you whether to freeze releases. Serial composition is equally unforgiving. If a request needs services with availabilities $A_1, \dots, A_k$ independently, then

$$
A_{\text{total}} = \prod_{i=1}^{k} A_i, \qquad
1 - A_{\text{total}} \approx \sum_{i=1}^{k} (1 - A_i) \ \text{for small error rates.}
$$

Five dependencies at $99.95\%$ each therefore give roughly $99.75\%$ end to end, so a $99.95\%$ product target forces either fewer synchronous dependencies, fallbacks that convert dependency failure into degraded success, or dependency targets near $99.99\%$. Consistency has a parallel derivation. A quorum write with replication factor $n$, write quorum $w$ and read quorum $r$ guarantees overlap when $r + w > n$, but its latency is set by the $w$-th fastest replica, not the fastest. Widening quorums across regions thus buys durability with tail latency priced in round trips, which is why "strongly consistent and 30 ms globally" fails arithmetic before it fails implementation.

### Second worked example and sensitivity (hypothetical)

Hypothetical payments API: 5,000 peak QPS, p99 under 400 ms, $99.99\%$ availability, zero acknowledged-payment loss. The downtime allowance is about $4.3$ minutes per month, so a single availability-zone loss must be absorbed automatically; manual failover with a 15-minute detection-plus-promotion path already overspends the budget by more than $3\times$. Synchronous cross-region replication for zero loss adds one inter-region round trip, say $80$ ms, to every write, still inside 400 ms, so the conjunction is feasible. Now tighten p99 to $100$ ms while keeping zero loss and two continents: the replication round trip alone consumes most of the budget before TLS, queueing, or the payment processor, so something must yield — regional write ownership with asynchronous settlement, or an explicit acceptance that a region loss can lose seconds of acknowledged writes. Sensitivity check: relaxing availability to $99.9\%$ multiplies the monthly budget tenfold to $43$ minutes and makes tested manual failover viable, often saving more money than any code optimisation. Each nine should be bought deliberately, with its mechanism named.

### Edge cases and failure analysis

Targets fail at their definitions. Availability measured as successful HTTP responses rewards returning a fast, wrong, cached answer; latency measured server-side hides mobile last-mile delay that dominates user experience; a p99 computed over all endpoints lets a high-volume health check dilute a broken checkout. Correlated failure breaks the independence assumption in the product formula: shared DNS, a common identity provider, one cloud control plane, or a bad config pushed everywhere makes dependencies fail together, so multiplied nines overstate reality. Durability has its own trap — replication protects against disk loss but faithfully replicates logical corruption and accidental deletion, which only versioning, backups, and restore drills address. Finally, an SLO without a stated window invites gaming: $99.99\%$ over a year tolerates one 52-minute outage that a 30-day window would flag immediately.

### Decision rules and thresholds

Set latency targets from the slowest mandatory hop outward, and reject any target below one required round trip plus processing headroom. Choose the availability nine from failure cost and failover mechanism: if recovery is manual, do not promise beyond roughly $99.9\%$; automated multi-zone failover supports $99.95\%$; $99.99\%$ and above demand multi-region thinking, error-budget policy, and rehearsed degradation. Apply strong consistency only where an invariant violation costs money, safety, or legal exposure, and give every other operation a staleness bound in seconds. Re-derive the budget whenever a synchronous dependency is added, because each one spends nines whether or not anyone approved the purchase.

### Sources

- Google, The Site Reliability Workbook, Implementing SLOs: https://sre.google/workbook/implementing-slos/
- Gilbert and Lynch, Brewer's Conjecture and the Feasibility of Consistent, Available, Partition-Tolerant Web Services, ACM SIGACT News 33(2), 2002; summary and citation at https://www.nosqlsummer.org/papers/cap-theorem/

## Cheat sheet

- NFR = number + unit + workload + measurement point, per operation.
- 99.9/99.95/99.99% ≈ 43.2 / 21.6 / 4.3 min downtime per month.
- Serial dependencies multiply: 0.999³ ≈ 99.7%.
- Latency budget = sum of hop budgets; check against RTT physics.
- Concurrency = QPS × latency (Little's Law) sizes pools and threads.

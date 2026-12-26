---
title: Monolith vs microservices: honest trade-offs
group: 13 · Architecture patterns
order: 251
---
# Monolith vs microservices: honest trade-offs

## Definition
A monolith is a single deployable unit containing most application logic, typically with one database; microservices decompose the system into independently deployable services, each owning its data, communicating over networks. The honest trade-off is not old versus new: monoliths optimise development velocity, transactional consistency, and operational simplicity; microservices optimise independent scaling, team autonomy, and fault isolation — at the price of distributed-systems complexity (network failure, eventual consistency, observability, deployment coordination). Architecture should follow team size, domain complexity, and scaling shape, and modular monoliths occupy the productive middle for many systems.

## Intuition
In-process function calls are reliable, fast, and transactional; network calls are none of those. Microservices trade those properties for organisational and scaling independence. That trade pays when many teams collide in one codebase/deploy pipeline or components scale orders of magnitude apart — and bankrupts small teams who adopt the costs (service discovery, distributed tracing, data consistency, on-call surface) before the benefits exist.

## Diagram

```
Monolith:      [One deployable: modules + one DB]
Microservices: [Svc A] [Svc B] [Svc C] --network--> availability multiplies
               0.999^10 ~= 99.0% for a 10-hop synchronous chain
```

## How it works / Formal theory
**Where monoliths win.** Single-digit-to-low-double-digit teams; domain still being discovered (boundaries guessed wrong are cheap to refactor in-process, expensive across services); strong transactional requirements (orders/payments/inventory in one ACID transaction); simple deployment, debugging, and local development; latency-sensitive internal interactions. A modular monolith enforces internal boundaries (modules with explicit interfaces, no cross-module table access, architecture tests) so extraction later is feasible — most benefits of decomposition without network costs.

**Where microservices win.** Many teams needing independent deploy cadence (deploy coordination is the real bottleneck, measured in lead time and merge conflicts); components with divergent scaling (image processing vs API), availability, or compliance needs; polyglot requirements; fault isolation so one component's failure/crash loop does not take everything. Prerequisites that are not optional: automated deployment pipelines, observability (tracing, RED per service), service discovery/load balancing, API versioning discipline, data ownership with eventual-consistency patterns (outbox, sagas), and platform/on-call maturity. Without them, you get a distributed monolith: services that must deploy together, share a database, and fail together — worst of both.

**Costs quantified.** Each service adds fixed overhead: pipeline, dashboards/alerts, on-call ownership, dependency updates, security patching. Hypothetical: 5 engineers, 20 services → each engineer owns 4 services' operations; feature work requiring 3-service changes needs coordinated releases. Availability maths: a request traversing 10 services each 99.9% available yields ~99.0% end-to-end if failures are independent and unmitigated (0.999^10 ≈ 0.990) — retries, timeouts, fallbacks, and redundancy are mandatory, not garnish. Latency: each network hop adds milliseconds and tail multiplication; fan-out to 20 services makes p99 the max of 20 draws.

**Decision heuristics.** Start monolith/modular monolith; extract services along proven seams when a specific pain (deploy contention, scaling, isolation) is measured. Conway's law: service boundaries will mirror team boundaries whether planned or not — design both together.

## Worked example
Hypothetical: a 12-engineer startup, product-market fit still forming, runs a modular monolith: one deploy pipeline, 15-minute deploys, single Postgres, p99 API 180 ms. Pain points measured: report generation saturates CPU and slows checkout (scaling divergence), and deploys queue behind a weekly release train as team grows to 30. Extraction sequence: first the reporting workload into a worker service reading via events/replica (isolates CPU, no transactional coupling), later notifications. Checkout/orders/inventory stay monolithic while transactional integrity matters and one team owns them. Two years on: 4 services plus core monolith, each extraction justified by a measured pain. Contrast the counterfactual: 25 microservices at month three, three engineers doing platform work, distributed transactions for orders, feature lead time doubled. Numbers illustrative; the sequencing principle is the lesson.

## Comparisons & trade-offs
| Dimension | Monolith (modular) | Microservices |
|---|---|---|
| Deploy independence | One pipeline, coordinated | Per-service, team-autonomous |
| Consistency | ACID transactions | Eventual; sagas/outbox |
| Latency | In-process calls | Network hops, tail multiplication |
| Scaling | Whole app scales together | Per-component scaling |
| Fault isolation | Process-wide blast radius | Contained if designed for it |
| Refactoring boundaries | Cheap | Expensive (APIs, data migration) |
| Ops overhead | One system to observe/patch | N pipelines, dashboards, on-calls |
| Team fit | Small/medium, domain emerging | Many teams, stable boundaries |

## Failure modes & traps
- **Microservices as résumé architecture** for a five-person team with an undiscovered domain.
- **Distributed monolith**: shared database, synchronous call chains, lockstep deploys — all costs, no independence.
- **Splitting by technical layer** (UI service, logic service, data service) instead of business capability.
- **Ignoring availability multiplication** across synchronous hops without timeouts/fallbacks.
- **No platform investment**: hand-rolled deployment/observability per service does not scale past a handful.
- **Premature extraction** before module boundaries are proven inside the monolith.

## Interview follow-ups
**Q: When do microservices actually pay off?** A: When deploy contention between many teams, divergent scaling, or isolation requirements are measured pains, and platform maturity (CI/CD, observability, on-call) exists. The payoff is organisational throughput, not elegance.

**Q: What is a modular monolith?** A: One deployable with enforced internal module boundaries — explicit interfaces, no cross-module data access, architecture tests — preserving extraction options without network/distributed-data costs.

**Q: How do you handle transactions across services?** A: Avoid needing them: redesign boundaries so invariants live in one service; where unavoidable, sagas with compensations and transactional outbox for reliable events, accepting eventual consistency.

**Q: Availability of a 10-service synchronous chain?** A: Roughly the product of availabilities — 99.9%^10 ≈ 99.0% — unless mitigated by redundancy, retries with budgets, caching, and graceful degradation. Chains should be short and fallbacks designed.

**Q: First service to extract?** A: The one with measured divergent scaling or isolation pain and loose transactional coupling — reporting, notifications, media processing are classic first extractions.

## Cheat sheet
- Monolith: velocity, ACID, simple ops. Microservices: team/scale independence at distributed-systems cost.
- Modular monolith first; extract along proven seams when pain is measured.
- Distributed monolith (shared DB, lockstep deploys) is the failure mode to avoid.
- Availability multiplies across hops: 0.999^10 ≈ 99.0%; design timeouts/fallbacks.
- Prerequisites: pipelines, tracing/RED, discovery, versioning, data ownership, on-call maturity.

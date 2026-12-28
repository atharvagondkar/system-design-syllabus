---
title: Service boundaries and domain-driven design basics
group: 13 · Architecture patterns
order: 252
---
# Service boundaries and domain-driven design basics

## Definition
Service boundaries define what each service owns — data, logic, and invariants — and domain-driven design (DDD) provides the vocabulary for finding them: bounded contexts (a model and its language, consistent within a boundary), aggregates (clusters of objects with one consistency boundary and a root entity), domain events, and context mapping between models. The core principle: boundaries follow business capabilities and consistency needs, not technical layers or table shapes. A good boundary means most changes and most transactions stay inside one service; a bad one means every feature edits five services and every invariant needs a distributed transaction.

## Intuition
The same word means different things in different parts of a business: 'customer' to sales is a prospect, to billing a payer with a tax ID, to support a ticket history. DDD says stop forcing one universal model; each bounded context owns its model and language, and contexts integrate explicitly. Service boundaries drawn on these seams age well because they mirror how the business actually changes.

## Diagram

```
[Domain] --> [Bounded contexts] --> [Services: one owner per entity]
   invariants define aggregates; integrate via APIs/events, no shared tables
```

## How it works / Formal theory
**Finding boundaries.** Event storming / domain storytelling with domain experts surfaces commands, events, and policies; clusters of events around one aggregate suggest a context. Heuristics: (1) Consistency: invariants that must hold transactionally (order total = sum of lines; account balance never negative) define aggregate and usually service boundaries. (2) Change coupling: concepts that change together belong together; if two teams always edit both sides, the boundary is wrong. (3) Data ownership: each entity has exactly one owning service; others hold references (IDs) and read via APIs/events, never shared tables. (4) Capability: organise by business capability (pricing, fulfilment, identity) not CRUD entity — a 'customer service' doing everything customer-shaped becomes a god service.

**Aggregates and transactions.** An aggregate root enforces invariants for its cluster; external references point to the root ID only; one transaction modifies one aggregate (rule of thumb). Cross-aggregate/service consistency is eventual via domain events + outbox, with sagas for multi-step processes. Aggregate size trades contention (huge aggregates serialise writers) against consistency scope.

**Context mapping.** Relationships between contexts: published language/open-host service (stable public API), anti-corruption layer (translate a legacy/partner model into yours at the boundary), conformist (adopt upstream model), shared kernel (small shared model, deliberate coupling), customer-supplier. Naming the relationship prevents accidental coupling.

**Sizing.** No magic lines-of-code; a service should be ownable by one team (two-pizza heuristic), deployable independently, and large enough to contain a coherent capability. Too small (nanoservices) multiplies network/ops cost; too large recreates monolith contention. Boundaries are hypotheses: measure change coupling and cross-service transaction frequency, and redraw when evidence demands — inside a modular monolith first if unsure.

## Worked example
Hypothetical: an e-commerce platform decomposes into Catalogue, Pricing, Orders, Payments, Inventory, Fulfilment, Identity. Orders aggregate contains order lines and enforces total/status invariants transactionally; Inventory owns stock counts with reservation events; Payments owns authorisation/capture and never shares its tables. Checkout flow: Orders creates order (pending), requests payment authorisation (Payments), reserves stock (Inventory) via saga with compensations (void authorisation, release reservation) on failure. 'Product' in Catalogue (descriptions, media) differs from 'sellable item' in Pricing (price, tax class) and 'stock item' in Inventory (SKU, warehouse bins) — three models, integrated by IDs and events, each evolving independently. A pricing-rule change touches Pricing only; a warehouse-process change touches Fulfilment only. That change-locality, measured over quarters, is the return on boundary design.

## Comparisons & trade-offs
| Boundary style | Example | Coupling | Verdict |
|---|---|---|---|
| Business capability / bounded context | Pricing, Fulfilment | Low; events/APIs | Preferred |
| Technical layer | API svc, logic svc, DB svc | Total; every change spans all | Avoid |
| CRUD entity | Customer svc, Product svc (god services) | High; shared by all features | Avoid as primary split |
| Shared database tables | All services read orders table | Schema coupling, no ownership | Distributed monolith |
| Aggregate-aligned module | Orders module in monolith | In-process, refactorable | Good starting point |

## Failure modes & traps
- **One universal data model** forced across contexts, so every team's change risks every other team's semantics.
- **Shared tables between services** — ownership fiction; schema changes become multi-team negotiations.
- **Aggregates spanning services**, requiring distributed transactions for basic invariants.
- **Boundaries by org chart accidents** or by table, rather than capability and consistency.
- **Chatty fine-grained services** where one user action fans out to 15 synchronous calls.
- **No anti-corruption layer** against legacy/partner models, importing their concepts and quirks everywhere.

## Interview follow-ups
**Q: How do you find bounded contexts in practice?** A: Event storming with domain experts: map commands/events/policies, find where language shifts meaning and where invariants cluster. Validate with change-coupling data from the codebase and ticket history.

**Q: What makes a good aggregate?** A: A cluster whose invariants must hold transactionally, accessed via one root, sized to avoid writer contention. One transaction modifies one aggregate; cross-aggregate consistency is eventual via events.

**Q: Two services need the same data. Options?** A: One owns it; the other reads via API for freshness or subscribes to events and keeps a local read model. Shared tables are the option to reject.

**Q: When is a shared kernel acceptable?** A: Small, stable, truly common concepts (money, IDs) with joint ownership and versioning discipline. It is deliberate coupling, kept tiny.

**Q: Boundary turns out wrong. Now what?** A: Measure the pain (change coupling, cross-service transactions), then merge or split services incrementally — strangler-style — rather than big-bang redesign. Modular monolith boundaries are cheaper to redraw, hence starting there.

## Deep dive — derivations, edge cases and decision rules

**Measuring boundary quality: change coupling and aggregate contention.** Boundaries are hypotheses, and two measurements test them. The first is change coupling: over a quarter, let $F$ be the set of features or fixes, and count how many required changes in more than one context. If a fraction $\phi$ of changes cross a boundary, that boundary is taxing $\phi$ of all work with coordination, contract versioning, and multi-service testing; a healthy boundary keeps $\phi$ low for the pairs it separates, and a rising $\phi$ between two contexts is evidence they should merge or the seam should move. The second measurement is aggregate contention. An aggregate serialises writers to protect its invariants; with write arrival rate $\lambda$ and transaction hold time $h$, utilisation is $\rho = \lambda h$, and queueing delay inflates by roughly $1/(1-\rho)$ as $\rho$ approaches 1:

$$\rho = \lambda h, \qquad \text{delay factor} \approx \frac{1}{1-\rho}$$

An aggregate that is too large (one inventory record per warehouse, one account aggregate for a whole tenant) pushes $\lambda$ up until contention, not CPU, is the throughput ceiling. Boundary design is thus squeezed from both sides: too coarse and contention plus change coupling rise; too fine and cross-aggregate eventual consistency and chatty integration rise. The optimum sits where invariants are just inside and contention is just tolerable.

**Second example (hypothetical).** A ticketing platform models each event's seat inventory as one aggregate. A popular on-sale draws 2,000 reservation attempts per minute against one event, $\lambda \approx 33$/s, with transaction hold time $h = 25$ ms, giving $\rho = 33 \times 0.025 \approx 0.83$ and delay inflation around sixfold — buyers queue behind lock waits while servers idle. Sensitivity: halving hold time to about 12 ms (shorter transaction, less work under lock) drops $\rho$ to roughly 0.4 and delay inflation to under twofold, often cheaper than re-modelling. Splitting inventory by seating section into 10 aggregates divides $\lambda$ per aggregate by ten, $\rho \approx 0.08$, but a purchase spanning sections now needs cross-aggregate coordination. Doubling on-sale demand instead pushes $\rho$ past 1, where the queue grows without bound and timeouts, not fairness, decide who gets seats — the signal to add a waiting-room or pre-allocation design rather than bigger hardware.

**Edge cases beyond the usual list.** Reporting and analytics queries legitimately span contexts; forcing them through service APIs creates chatty, slow joins, so a read model or warehouse fed by events is part of boundary design, not a violation of it. Reference data (countries, currencies, tax tables) tempts shared-kernel sprawl until half the model is shared. Regulatory boundaries — payment card data, health records — can force a context split that domain logic alone would not choose. Anti-corruption layers lose information in translation, and the lost fields surface months later as reconciliation bugs. Temporal coupling hides in batch windows: two contexts that only interact nightly still share a failure mode at 2 a.m. Event ordering across aggregates is not guaranteed, so consumers must tolerate out-of-order facts with version checks.

**Decision rules.** If a large fraction of changes touches two contexts together, then merge them or move the seam, because measured change coupling outranks diagram elegance. If an aggregate's $\rho = \lambda h$ at peak exceeds roughly 0.7, then shrink the aggregate or shorten hold time, because contention delay is about to dominate. If an invariant must hold transactionally, then keep it inside one aggregate even at some contention cost, because eventual consistency cannot enforce it. If integration with a legacy or partner model is unavoidable, then build an anti-corruption layer, because importing foreign concepts contaminates your language permanently.

### Sources
- [Martin Fowler: Bounded Context](https://martinfowler.com/bliki/BoundedContext.html)
- [Martin Fowler: DDD Aggregate](https://martinfowler.com/bliki/DDD_Aggregate.html)

## Cheat sheet
- Bounded contexts: one model/language per boundary; 'customer' differs by context legitimately.
- Aggregates = transactional consistency boundary; one transaction, one aggregate; events between.
- One owner per entity; others reference by ID, integrate via APIs/events, never shared tables.
- Context mapping: open-host, anti-corruption layer, conformist, shared kernel (tiny).
- Judge boundaries by change locality and cross-service transaction frequency.

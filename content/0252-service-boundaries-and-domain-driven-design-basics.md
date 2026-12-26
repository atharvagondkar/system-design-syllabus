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

## Cheat sheet
- Bounded contexts: one model/language per boundary; 'customer' differs by context legitimately.
- Aggregates = transactional consistency boundary; one transaction, one aggregate; events between.
- One owner per entity; others reference by ID, integrate via APIs/events, never shared tables.
- Context mapping: open-host, anti-corruption layer, conformist, shared kernel (tiny).
- Judge boundaries by change locality and cross-service transaction frequency.

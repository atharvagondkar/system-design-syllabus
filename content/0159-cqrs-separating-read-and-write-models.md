---
title: CQRS: separating read and write models
group: 7 · Async & streaming
order: 159
---
# CQRS: separating read and write models

## Definition
CQRS (Command Query Responsibility Segregation) splits a system into a write model that handles commands and enforces invariants, and one or more read models shaped for specific queries, kept up to date asynchronously from the write side's changes or events. Commands mutate and return little; queries read denormalised views and never mutate. It is often paired with event sourcing but does not require it — a transactional database plus CDC-fed read stores is also CQRS.

## Intuition
The shape that makes writes safe (normalised, constrained, one row per fact) is rarely the shape that makes reads fast (joined, denormalised, sorted for one screen). Forcing one schema to serve both produces either slow queries with heroic joins or write paths tangled in denormalisation upkeep. CQRS lets each side be shaped for its job, paying with eventual consistency between them.

## Diagram

```text
Write side: commands --> normalised DB (invariants, txns)
                 | CDC / outbox events
                 v
Read side: projector --> denormalised read models (per query shape)
Reads scale independently; read models eventually consistent.
Cost: two models + projector to operate; use only when shapes diverge.
```

## How it works / Formal theory
The write side validates commands against current state and commits. Changes propagate via domain events, an outbox, or CDC to projectors that update read stores: a search index for full-text, a wide table for a feed, a cache for hot lookups, a columnar store for analytics. Read models can be rebuilt by replaying the change stream. The consistency contract changes explicitly:

```
write latency:   command -> committed (strong, on write model)
read freshness:  commit -> projected, lag = projection delay (eventual)
read-your-writes: needs session token / version check, or read from write side
```

Lag is usually milliseconds to seconds; the design must decide what users see in that window. Techniques include returning the new state in the command response (so the UI need not re-read), version tokens the read side waits for, and optimistic UI updates. Scaling is asymmetric: reads typically outnumber writes 10:1 to 1000:1, so read replicas/indexes scale independently while the write model stays small and strongly consistent. CQRS at the service level also clarifies ownership: the write model is the source of truth; every read model is disposable.

## Worked example
Hypothetical: a marketplace product page needs title, price, seller rating, stock, and review summary — five tables joined — at 30,000 reads/sec, while writes (price/stock changes) are 300/sec. A single normalised database spends most CPU on joins and cache misses. With CQRS, writes go to Postgres; Debezium streams changes to a projector maintaining a denormalised document per product in a search store. Reads become single-document fetches at ~2 ms. Projection lag measures p99 800 ms, so a seller changing a price sees the new value immediately from the command response, while buyers may see the old price for under a second — acceptable, and checkout re-validates price against the write model before charging, so staleness never causes a wrong charge.

A lighter-weight variant applies the same split inside one database: normalised tables for writes, materialised views or summary tables refreshed by triggers or scheduled jobs for reads. That keeps operational simplicity while capturing much of the benefit, and it is often the right first step before introducing separate read stores, projectors, and the monitoring they require.

## Comparisons & trade-offs

| Aspect | Single model | CQRS |
|---|---|---|
| Read performance | Joins, indexes compromise | Per-query denormalised views |
| Consistency | Immediate everywhere | Eventual on reads; lag must be designed for |
| Scaling | Reads and writes scale together | Independent; read side scales out |
| Complexity | One schema, one path | Projectors, replay, lag monitoring |
| Schema change | Migration affects all | Read models rebuild independently |
| Failure surface | DB down = everything down | Projector down = stale reads, writes continue |

## Failure modes & traps
- Adopting CQRS for a CRUD app with modest reads; you buy eventual-consistency bugs and projector operations for nothing.
- Users not seeing their own writes (post then refresh, post gone) because read-your-writes was never designed.
- Projector lag unmonitored: reads silently serve minutes-old data during an incident.
- Read models treated as sources of truth by other teams, then a rebuild wipes their hand-edited data.
- Commands that need read-model data to validate (checking a denormalised counter) creating races; invariants belong on the write model.
- Duplicated business logic in projectors that drifts from write-side rules.

## Interview follow-ups
**Q1: CQRS without event sourcing — how?** Write to a relational DB, stream changes via outbox/CDC to projectors. Event sourcing is one way to produce the change stream, not a prerequisite.
**Q2: How do you guarantee read-your-writes?** Return state from the command, use version tokens and wait/poll on the read side, route the user's immediate reads to the write model, or optimistic UI. Pick per surface.
**Q3: A projector falls an hour behind. Impact and recovery?** Reads are stale but writes unaffected; fix the projector, let it catch up (or rebuild into a fresh store and swap), and surface staleness if users act on the data.
**Q4: Where do you validate "username must be unique"?** On the write model with a unique constraint — never against an eventually consistent read model.

## Cheat sheet
- Write model: invariants, normalised, strongly consistent. Read models: denormalised per query, eventually consistent.
- Propagation via events/outbox/CDC; read models are disposable and rebuildable.
- Design the lag window: command responses, version tokens, optimistic UI.
- Validate invariants only against the write model.
- Monitor projection lag as a first-class SLI.
- Skip CQRS when one schema serves reads and writes comfortably.

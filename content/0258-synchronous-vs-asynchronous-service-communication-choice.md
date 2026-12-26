---
title: Synchronous vs asynchronous service communication choice
group: 13 · Architecture patterns
order: 258
---
# Synchronous vs asynchronous service communication choice

## Definition
Choosing synchronous versus asynchronous communication between services is choosing coupling in time: synchronous (REST/gRPC request-response) means the caller waits, both parties must be available, and the answer is immediate and consistent; asynchronous (queues, event streams, pub/sub) means the caller hands off work and continues, the callee processes when able, and completion is eventual and must be signalled separately. Most real systems mix both: synchronous for queries and user-facing commands needing immediate answers, asynchronous for workflows, notifications, and anything that can lag without harming the user.

## Intuition
The question to ask per interaction: does the caller need the answer to proceed, and what happens if the callee is slow or down? If checkout cannot confirm without payment authorisation, that hop is synchronous and its availability multiplies into checkout's. If sending the confirmation email can lag ten minutes, making it synchronous only adds failure modes. Async is not 'more scalable' in the abstract — it moves complexity from waiting to state management: pending states, callbacks, ordering, and reconciliation.

## Diagram

```
Sync:  [A] --request, wait--> [B]   (latency + availability multiply)
Async: [A] --message--> [Queue] --> [B]  (decouples peaks, eventual)
```

## How it works / Formal theory
**Synchronous profile.** Immediate consistency, simple mental model, natural error propagation, request-scoped tracing. Costs: availability multiplication across chains (0.999^5 ≈ 99.5%), tail-latency multiplication in fan-out, thread/connection held while waiting, cascading failure via retry storms and pool exhaustion. Mitigations: timeouts with deadlines, circuit breakers, bulkheads, retries only where idempotent with backoff/jitter and budgets, caching/fallbacks.

**Asynchronous profile.** Temporal decoupling (callee down = backlog, not caller failure), load levelling (queue absorbs spikes, consumers process at sustainable rate), natural fan-out to many consumers, replayability. Costs: eventual consistency and pending-state UX, ordering/duplication handling, harder debugging, queue infrastructure and lag management, and the need for completion signalling (callbacks/webhooks, polling, push). Async request-reply over queues is possible but usually signals a synchronous interaction in disguise — with worse latency.

**Decision framework.** (1) Answer needed now? Query/read-your-writes → sync. (2) User waiting? Interactive path budgets latency; background work → async. (3) Failure semantics: must the operation fail atomically with the caller, or can it retry for hours? (4) Load shape: spiky producer, steady consumer → queue levelling. (5) Fan-out: one fact, many reactors → pub/sub. (6) Consistency: invariant spanning both sides → sync transaction or saga with compensation. Hybrid patterns: sync accept + async process (202 Accepted with status URL), sync query over async-built read models (CQRS), async workflow with sync status polling.

**Capacity maths.** Sync chain capacity is min of links at peak; async decouples peaks: hypothetical checkout peak 5,000 orders/s for 10 minutes, fulfilment capacity 1,000/s sustained — queue absorbs (5,000−1,000)×600 = 2.4 million messages, draining over ~40 minutes post-peak, provided message size × backlog fits broker storage and lag SLOs accept it.

## Worked example
Hypothetical design review for a booking platform: search/availability — synchronous (user waiting, freshness matters, cacheable). Booking creation — synchronous command returning confirmed/pending within 2 s, calling payment authorisation synchronously (must know), but ticket issuance, email/SMS, loyalty points, and analytics via events. Supplier confirmation that takes minutes — async with webhook/polling and explicit pending state in UI. Price-change notifications to partners — pub/sub fan-out. Nightly reconciliation — batch/async with DLQ. Availability budget: synchronous path touches 3 services at 99.95% each → ~99.85% composite before mitigations, so payment gets a fallback provider and search degrades to cached results. Every hop's sync/async choice is justified by answer-needed, failure semantics, and load shape — not by fashion.

## Comparisons & trade-offs
| Criterion | Synchronous | Asynchronous |
|---|---|---|
| Caller needs answer | Immediate, consistent | Eventual; pending states |
| Availability coupling | Multiplies across chain | Decoupled; backlog absorbs outage |
| Latency | RTT + callee time; tail multiplies | Queue wait + processing |
| Load spikes | Whole chain must scale | Queue levels; consumers steady |
| Error handling | Immediate, in-context | DLQ, retries, reconciliation |
| Debugging | Trace waterfall | Causality/lag tooling |
| Typical fit | Queries, user commands, auth | Workflows, notifications, fan-out, batch |

## Failure modes & traps
- **Synchronous chains of 8 services** with no timeouts/fallbacks, availability and tail latency multiplying silently.
- **Async where the user needs the answer**, producing polling hacks and confused UX.
- **Fire-and-forget without DLQ/monitoring**: work silently vanishing is worse than a visible failure.
- **Retries on non-idempotent sync calls** causing duplicate charges/bookings.
- **Queue as database**: unbounded backlog as a substitute for capacity planning, lag growing for days.
- **Async request-reply** reimplementing RPC over queues with worse latency and tooling.

## Interview follow-ups
**Q: How do you decide per interaction?** A: Ask: answer needed now, user waiting, atomic failure required, load shape, fan-out, consistency span. Sync for immediate answers/queries; async for lag-tolerant work, spikes, and fan-out.

**Q: Sync accept + async process pattern?** A: Validate and persist synchronously, return 202 with a status resource, process asynchronously, signal completion via webhook/push/polling. User gets fast acknowledgement with honest pending state.

**Q: Availability maths for sync chains?** A: Composite ≈ product of link availabilities without mitigation: five 99.9% hops ≈ 99.5%. Shorten chains, add fallbacks/caching, or move hops async to break the multiplication.

**Q: When does async hurt?** A: When consistency/immediacy is required, when ordering is strict and global, or when the team lacks lag/DLQ/reconciliation tooling — complexity moves, it does not vanish.

**Q: Retries: sync vs async?** A: Sync retries need idempotency, backoff/jitter, and budgets to avoid storms. Async redelivery is built-in but demands idempotent consumers and poison-message handling.

## Cheat sheet
- Sync = answer now, availability/latency multiply; async = decouple, pending states and lag to manage.
- Decide by: answer-needed, user waiting, atomicity, load shape, fan-out, consistency span.
- Hybrid: 202 Accepted + status/webhook; CQRS read models for sync queries over async writes.
- Sync mitigations: deadlines, circuit breakers, bulkheads, idempotent retry budgets.
- Async mitigations: idempotent consumers, DLQ/replay, lag SLOs, completion signalling.

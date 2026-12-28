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

## Deep dive — derivations, edge cases and decision rules

**Availability and latency multiplication, queue levelling.** For a synchronous chain of $n$ hops with availabilities $a_i$ and no fallback, composite availability is the product $\prod a_i$, so each additional hop costs roughly its unavailability added to the total: five hops at 99.9% give about 99.5%, and ten give about 99.0%. Latency behaves similarly at the tail: the p99 of a serial chain is not the sum of p99s, but the probability that at least one hop is slow grows with $n$ as in any fan-out. Asynchronous hops replace multiplication with backlog: a queue between producer rate $\lambda(t)$ and consumer capacity $\mu$ absorbs the integral of excess, $Q=\int \max(0,\lambda(t)-\mu)\,dt$, and the cost is delay $Q/\mu$ for the last message rather than failure. The trade can be priced: synchronous design pays for peak capacity everywhere, $\sum \text{peak}_i$, while asynchronous design pays for sustained capacity plus storage for $Q$ and the engineering of pending states. Retry policy bridges the two: a synchronous call retried $r$ times multiplies offered load by up to $r+1$ during an outage, converting a latency problem into a capacity collapse unless budgets cap total retries as a fraction of requests.

$$A_{\text{chain}}=\prod_{i=1}^{n} a_i \qquad Q=\int \max(0,\lambda(t)-\mu)\,dt$$

**Second example (hypothetical).** A ticketing platform sells 40,000 tickets in a 15-minute on-sale spike, about 44 sales per second average but peaking at 300 per second for 3 minutes. Payment authorisation is synchronous at 300 per second capacity, while ticket issuance and email run asynchronously at 60 per second sustained. Excess issuance work is roughly $(300-60)\times180=43{,}200$ messages, draining over about 12 minutes after the spike. Sensitivity check: if peak doubles to 600 per second for the same 3 minutes, backlog rises to about 97,200 messages and drain time to roughly 27 minutes, while synchronous payment capacity must also double or checkout itself queues; if consumer capacity halves to 30 per second, drain stretches beyond 24 minutes and support tickets about missing emails become the real cost. The queue converts a capacity bill into a delay and communication problem, which is usually the right trade for email and the wrong one for payment confirmation.

**Edge cases beyond the usual list.** Synchronous calls over connection pools can deadlock when a service calls itself through the same bounded pool, a failure invisible in dependency diagrams. Asynchronous messages with large payloads can exceed broker limits only for the largest tenants, failing selectively. Ordering guarantees evaporate when a queue is scaled with multiple consumers, breaking workflows that assumed FIFO end to end. A webhook callback to a partner that is down needs its own retry and signing discipline, or completion signalling becomes the unreliable hop. Polling for async completion at fixed intervals from many clients recreates synchronous load on the status endpoint. Clock skew between producer and consumer corrupts delay-based scheduling and message expiry.

**Decision rules.** If the caller cannot proceed without the answer and a human is waiting, then use synchronous calls with deadlines because async pending states would only be polled. If producer peaks exceed consumer capacity by a large factor for short bursts, then insert a queue because backlog storage is cheaper than peak capacity everywhere. If a hop's unavailability would break the composite SLO, then add a fallback, cache, or move it async because multiplication is unforgiving. If retries are enabled, then cap them with a budget as a fraction of requests because unbounded retries manufacture load during outages. If completion matters to a partner system, then design webhooks with signing, retries, and a polling fallback because fire-and-forget signalling will silently diverge. If ordering must be strict and global, then reconsider the design because neither scaled queues nor parallel sync calls preserve it cheaply.

### Sources
- [Google SRE Book: Addressing Cascading Failures](https://sre.google/sre-book/addressing-cascading-failures/)
- [Amazon SQS Developer Guide](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/welcome.html)

## Cheat sheet
- Sync = answer now, availability/latency multiply; async = decouple, pending states and lag to manage.
- Decide by: answer-needed, user waiting, atomicity, load shape, fan-out, consistency span.
- Hybrid: 202 Accepted + status/webhook; CQRS read models for sync queries over async writes.
- Sync mitigations: deadlines, circuit breakers, bulkheads, idempotent retry budgets.
- Async mitigations: idempotent consumers, DLQ/replay, lag SLOs, completion signalling.

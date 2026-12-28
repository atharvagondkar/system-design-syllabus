---
title: Sync vs async communication patterns
group: 2 · Fundamentals
order: 39
---

# Sync vs async communication patterns

## Definition

Synchronous communication means the caller blocks (logically, even if threads are non-blocking) until the callee returns a result or an error, so both parties must be available at the same moment and the caller's latency includes the callee's. Asynchronous communication decouples them in time: the caller hands work to a queue, log, or callback registry and continues, while a consumer processes it later. The distinction is about coupling in time and failure, not about threads, HTTP versus messaging products, or whether code uses async/await syntax.

## Intuition

Think of a phone call versus leaving a parcel at a depot. A call gives an immediate answer and immediate knowledge of failure, but ties up both people and fails if the other side is busy. The depot absorbs bursts, survives the recipient being away, and lets many couriers work in parallel, yet the sender no longer knows when, or whether, delivery happened without tracking. Most real systems mix both: accept synchronously, do the slow or fan-out work asynchronously, and expose status for the caller to poll or subscribe to.

## Diagram

```text
Sync:  Caller --request--> Service --response--> Caller (waits, coupled)
Async: Caller --event--> Queue/Log --> Consumer (later, decoupled)
       Caller continues; ordering/idempotency become consumer's job
```

## How it works / Formal theory

Availability multiplies along a synchronous chain. If a request calls three services serially, each 99.9% available, and any failure fails the request, composite availability is roughly 0.999^3 = 99.7%, about 26 hours of downtime a year instead of 8.8. Latency also composes: serial calls add, parallel calls take the maximum plus coordination overhead, and tail latencies compound because a p99 caller often waits on at least one slow downstream. This is why synchronous graphs should be shallow, with deadlines, and why non-essential work (emails, analytics, thumbnailing, notifications) is pushed off the request path.

Async handoff changes the failure question from 'did it succeed?' to 'will it eventually succeed, how many times, and in what order?' Queues give at-least-once delivery in practice, so consumers must be idempotent; ordering is usually per-partition or per-key, not global. Backlog becomes the key health signal: if arrival rate λ exceeds service rate μ, queue length and therefore delay grow without bound, and the system must shed, scale consumers, or apply backpressure to producers. Async also buys load levelling — a spike is stored rather than rejected — at the cost of staleness and harder end-to-end tracing, which needs correlation IDs carried in message headers.

Choose per interaction, not per system. Synchronous fits when the caller needs the answer to proceed (authorise a payment, check inventory before confirming), when latency budget allows it, and when failure must be known immediately. Asynchronous fits when work is deferrable, bursty, fan-out, retryable, or when the producer must not be held hostage by a slow consumer. Hybrid patterns dominate: synchronous accept with a 202 and job ID, request-reply over queues with a reply topic, and the transactional outbox, where a database commit and an event publish are made atomic locally and relayed asynchronously.

```text
composite_availability = product of serial dependencies
backlog_growth_per_sec = arrival_rate - service_rate   (must be <= 0 sustained)
async_delay ≈ queue_depth / consumer_throughput
```

```text
Client ──sync──▶ API ──sync──▶ Payments
                  │
                  └──async──▶ [Queue] ──▶ Email / Analytics / Thumbnails
```

## Worked example

Hypothetical: checkout receives 2,000 orders/min at peak. Payment authorisation (300 ms p95) stays synchronous because the user needs a yes/no. Sending the confirmation email takes 800 ms p95 via a third party and fails 1% of the time; done synchronously it would add that latency to every checkout and fail orders for an email problem. Instead the order service writes the order and an outbox row in one transaction, a relay publishes to a queue, and 4 email workers each handling 10 messages/s drain 40/s against an arrival rate of 33/s. Utilisation is 83%, so a 5-minute provider outage builds a backlog of about 10,000 messages that clears in roughly 25 minutes at the spare 7/s — acceptable for email, and the number tells you exactly when it would not be.

## Comparisons & trade-offs

| Dimension | Synchronous | Asynchronous |
|---|---|---|
| Coupling | Caller and callee up together | Decoupled in time |
| Latency | Sum/max of callees, tail compounds | Accept is fast; completion delayed |
| Failure visibility | Immediate error | Delayed; needs status/DLQ |
| Burst handling | Rejects or queues at threads | Queue absorbs, backlog grows |
| Ordering/duplicates | Natural per request | Per-key at best; duplicates expected |
| Best for | Decisions the caller needs now | Deferrable, fan-out, retryable work |

## Failure modes & traps

- Making everything synchronous creates a distributed monolith: one slow leaf service exhausts thread pools everywhere upstream and availability is the product of every hop.
- Making everything asynchronous hides failure: users see 'accepted' for work that lands in a dead-letter queue, so every async path needs a visible status, retry policy, and DLQ alarm.
- Assuming exactly-once delivery from a queue leads to double charges and duplicate emails; design consumers to be idempotent and treat redelivery as normal.
- An unbounded queue converts overload into unbounded delay instead of rejection; set depth/age alarms and a shedding policy before launch.
- Losing correlation IDs at the async boundary makes incidents undebuggable; propagate trace and business IDs in message metadata.

## Interview follow-ups

**Q: When would you keep a call synchronous despite a slow downstream?**

When the caller cannot proceed correctly without the answer — payment authorisation, stock reservation — and a wrong optimistic answer is worse than waiting. Then bound it with a deadline, circuit breaker, and a defined fallback such as 'pending verification' rather than pretending success.

**Q: How do you tell the user the result of async work?**

Return 202 with a job/resource ID, persist status transitions (queued, running, done, failed), and offer polling, webhooks, or push. The status store is part of the design, not an afterthought, and it needs retention and ownership checks.

**Q: A queue's depth keeps growing. What are your levers?**

Raise consumer throughput (scale out, batch, fix the slow dependency), reduce arrivals (shed low-priority producers, rate-limit), or accept and communicate delay. First check whether one poison message or a hot partition is throttling an otherwise healthy fleet.

**Q: Does async improve availability?**

For the producer, yes: it can accept work while consumers are down. For the end-to-end outcome, only if the backlog drains within the freshness budget; otherwise you have traded errors for silent staleness.

**Q: How do you test async flows?**

Contract tests on message schemas, consumer idempotency tests with duplicate delivery, and end-to-end checks on status transitions and DLQ behaviour, plus load tests that measure drain time after an outage, not just steady-state throughput.

## Deep dive — derivations, edge cases and decision rules

Synchronous and asynchronous communication differ in how latency, availability and failure compose. A synchronous chain of depth $d$ has latency at least the sum of serial calls and availability at most the product of the callees, $A_{\text{chain}}=\prod_{i=1}^{d}A_i$, while parallel fan-out takes the maximum latency, so tail behaviour is governed by order statistics: with fan-out $n$ and per-call p99 latency, the probability at least one call exceeds p99 is $1-0.99^{n}$, already 63% at $n=100$. Thread or connection occupancy follows Little's law, $L=\lambda W$, so slow synchronous callees inflate caller concurrency until pools exhaust — the mechanism behind cascading failure, mitigated by deadlines, bulkheads and circuit breakers. Asynchronous handoff replaces that coupling with queueing: for arrival rate $\lambda$ and aggregate service rate $\mu=c\mu_1$ across $c$ consumers, stability requires $\rho=\lambda/\mu<1$, mean waiting time in an $M/M/1$ approximation is

$$W_q=\frac{\rho}{\mu-\lambda}, \qquad L_q=\lambda W_q$$

so delay diverges as utilisation approaches one, and backlog age, not queue length alone, is the user-visible signal. Ordering and delivery guarantees weaken correspondingly: at-least-once delivery plus consumer idempotency is the practical contract, ordering is per key or partition, and exactly-once end-to-end is achievable only by coupling consumption with transactional state changes.

**Second worked example (hypothetical).** An order API synchronously calls inventory, pricing, fraud and shipping-quote services, each 99.95% available with 40 ms p50 and 300 ms p99. Serial availability is $0.9995^{4}\approx99.8\%$ and p99 latency compounds toward the sum of slow calls. Moving shipping-quote and fraud enrichment to an asynchronous workflow after accepting the order leaves two synchronous calls (99.9% composite) and returns a pending status; a queue absorbing 3,000 orders/s with consumers processing 50/s each needs $c>60$ consumers for stability, and at $c=75$, $\rho=0.8$, backlog drains after a 10-minute downstream outage at $\mu-\lambda=750$/s, clearing a 1.8M-message backlog in 40 minutes. Sensitivity: at $c=62$, $\rho\approx0.97$, drain rate falls to 100/s and the same backlog needs five hours — near-saturation queueing punishes small under-provisioning disproportionately.

Edge cases: synchronous retries without idempotency duplicate side effects and amplify load during outages (retry storms multiply $\lambda$ precisely when $\mu$ falls); asynchronous systems hide failure as growing lag, poison messages that block a partition, and out-of-order events that resurrect deleted state; request-reply over queues reintroduces coupling with worse latency; dual writes to a database and a queue without an outbox lose events on crash between the two. Deadlines must propagate synchronously, while correlation IDs must propagate asynchronously, or tracing and debugging collapse.

Decision rules: keep synchronous graphs shallow (two to three hard dependencies), deadline-bounded, and reserved for answers the caller truly needs now; push notifications, analytics, media processing and fan-out to queues with idempotent consumers, per-key ordering where required, dead-letter handling and backlog-age alerts; provision consumers for $\rho\le0.7$ at peak so backlogs drain; use the transactional outbox for database-plus-event atomicity; and expose asynchronous status explicitly rather than pretending the operation completed.

Hybrid patterns deserve explicit naming in designs: accept-and-poll, webhook callback, and streaming responses each place the coupling differently and suit different latency tolerances. Backpressure must be designed end to end, from consumer lag signals through producer throttling, or queues merely move overload into storage. Schema evolution for messages mirrors API versioning, with additive changes and tolerant readers, because messages already queued outlive the deploy that produced them. Load testing should include downstream outage scenarios, verifying that synchronous paths shed load and asynchronous backlogs drain within stated objectives.

### Sources

- Apache Kafka documentation: https://kafka.apache.org/documentation/
- Amazon SQS developer guide: https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/welcome.html

## Cheat sheet

- Sync = coupled in time; availability multiplies, latency adds (serial) or maxes (parallel).
- Async = queue/log handoff; at-least-once, idempotent consumers, per-key ordering at best.
- Backlog health: arrival λ must stay below service μ; delay ≈ depth / throughput.
- Hybrid default: sync accept (202 + ID), async execution, poll/webhook for outcome.
- Outbox pattern makes DB commit + event publish atomic without distributed transactions.

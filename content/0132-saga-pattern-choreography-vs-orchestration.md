---
title: Saga pattern: choreography vs orchestration
group: 6 · Distributed systems theory
order: 132
---
# Saga pattern: choreography vs orchestration

> 6.2 Consensus & coordination · Priority P0

## Definition

The saga pattern implements a long-running business transaction spanning multiple services as a sequence of local transactions, each with a compensating transaction that semantically undoes it. If a step fails, compensations for completed steps run in reverse order. **Choreography**: services react to each other's events with no central controller. **Orchestration**: a central orchestrator tells each service what to do and tracks progress. Sagas give atomicity in effect — all steps or compensated — without distributed locks, at the price of intermediate states being visible and compensations being business logic, not rollback.

## Intuition

Booking a trip touches flights, hotels and payment, owned by different systems that will never join one ACID transaction. A saga accepts that each booking commits locally and visibly; if the hotel step fails after the flight booked, the system cancels the flight — a real-world compensation that may cost a cancellation fee, unlike a database rollback that erases history. Designing a saga means designing the undo for every step, including steps that cannot truly be undone (a sent email needs a follow-up correction, not an unsend).

## Diagram

```text
Orchestration: Saga coordinator --> step1 --> step2 --> step3
                    | fail: compensations in reverse (refund, release)
Choreography:  step1 --event--> step2 --event--> step3 (no centre)
No distributed lock; intermediate states visible; design compensations.
```

## How it works / Formal theory

Each step: local transaction plus event publication (via transactional outbox) in choreography, or command/response with the orchestrator in orchestration. The orchestrator persists saga state (step, status, compensation stack) so crashes resume rather than restart. Ordering of compensations is reverse of completion; compensations must be idempotent because they will be retried. Isolation is absent — concurrent transactions see intermediate states — so countermeasures include semantic locks (marking records "pending"), commutative updates, and re-reading state before finalising.

```
Orchestrated saga:
  Orchestrator -> ReserveFlight -> ok
               -> ChargeCard    -> ok
               -> ReserveHotel  -> FAIL
  Compensate: RefundCard, CancelFlight   (reverse order, idempotent)
Choreographed: FlightReserved event -> payment service charges -> PaymentDone
               -> hotel service books; failure events trigger compensations
```

Temporal, AWS Step Functions and Cadence are orchestration platforms providing durable execution, timers and retries; choreography typically rides Kafka/RabbitMQ events with each service owning its reactions.

## Worked example (hypothetical)

Hypothetical: an order saga — reserve inventory, charge payment, arrange shipping — at 500 orders/sec. Orchestrated version: the orchestrator persists state per order (a few KB), calls each service with idempotency keys, and times out steps after 10 seconds. Payment succeeds but shipping fails for 0.5% of orders (2.5/sec): compensations refund payment and release inventory, completing within seconds; customers see "order cancelled, refund issued" rather than a silent disappearance. Choreographed version removes the orchestrator bottleneck but debugging "where is order 123 stuck?" requires tracing events across three services, and adding a fourth step (fraud check) means modifying event contracts in several places. Rule of thumb: choreography for 2–3 steps with stable flows, orchestration when steps, branching or observability needs grow.

## Comparisons & trade-offs

| Aspect | Choreography | Orchestration |
| --- | --- | --- |
| Coupling | Services know events, not each other | Services know orchestrator commands |
| Visibility | Scattered; tracing needed | Central saga state, easy queries |
| Change cost | Event contract changes ripple | Modify orchestrator flow in one place |
| Failure handling | Each service reacts to failure events | Orchestrator drives compensations |
| Bottleneck/SPOF | None central | Orchestrator must be HA/durable |
| Fits | Few steps, simple flows | Complex, long, branching flows |

## Failure modes & traps

- Compensation that is not idempotent, double-refunding when retried.
- Steps with no meaningful compensation (sent notification, shipped goods) placed early instead of last.
- No semantic lock, so users act on intermediate states (spending a balance that will be compensated away).
- Saga state kept only in memory; orchestrator crash loses track of in-flight orders.
- Treating saga as ACID: intermediate visibility and compensation side effects are inherent, not bugs.

## Interview follow-ups

**Q: Saga vs 2PC?** A: 2PC gives isolation and atomicity but blocks and couples availability; sagas give eventual atomicity via compensation, no locks, visible intermediates.

**Q: Choreography or orchestration for a 6-step onboarding flow?** A: Orchestration — branching, timers, human steps and observability outweigh the central component cost.

**Q: How make compensations safe?** A: Idempotency keys, state checks before acting, retries with backoff, and alerting on compensation failure for manual repair.

**Q: Where do pivot transactions fit?** A: The pivot is the step after which the saga must go forward (compensations no longer possible); design so pre-pivot steps compensate and post-pivot steps retry until success.

**Q: How test sagas?** A: Fault injection per step, verifying compensations run in reverse, idempotently, and saga state survives orchestrator restarts.

Saga observability deserves explicit design: a queryable saga log showing each instance's step, attempts, compensations and stuck duration, plus alerts on sagas exceeding their expected completion time. Without it, failed compensations accumulate silently until customers or finance notice. Idempotency keys per step, correlation IDs across services, and a manual-repair tool for operators to retry or force-compensate stuck sagas are part of the pattern in production, however rarely they appear in diagrams. Budget for them when estimating saga implementation cost; the happy path is the smallest part of the work.

## Deep dive — derivations, edge cases and decision rules

A saga replaces one atomic decision with a sequence of local transactions $T_1, \dots, T_k$, each paired with a compensation $C_i$. The correctness condition is not rollback but semantic equivalence: after a failure at step $j$, executing $C_{j-1}, \dots, C_1$ should leave the business in a state indistinguishable from never having started, except for audit history and real-world side effects such as fees. The probability arithmetic is unforgiving. If step $i$ succeeds with probability $p_i$ independently, the saga completes without compensation with probability

$$P_{\text{clean}} = \prod_{i=1}^{k} p_i, \qquad P_{\text{compensate}} = 1 - \prod_{i=1}^{k} p_i$$

so six steps at $99\%$ each still send about $5.9\%$ of instances down the compensation path. Compensation is therefore not an error path to bolt on; at scale it is a routine traffic class needing its own capacity, idempotency, and monitoring. The pivot transaction splits the saga: steps before it are compensatable, the pivot itself is the point of no return, and steps after it must be retriable until they succeed, because undo is no longer available.

Isolation anomalies follow from visibility. A concurrent reader can observe the state after $T_2$ but before $T_3$, and act on it — the classic lost-update and dirty-read problems reappear at business level. Countermeasures are semantic: a status field acting as a semantic lock ("reservation pending"), commutative operations that tolerate reordering, and re-validation at the pivot step, where the saga re-reads state and aborts via compensation if the world changed underneath it.

**Second worked example (hypothetical).** A loan-disbursement saga has six orchestrated steps: verify KYC, reserve funds, create loan account, disburse to bank, schedule repayments, notify borrower. Suppose daily volume is $40{,}000$ applications and per-step success rates are $0.98, 0.995, 0.999, 0.97, 0.999, 0.99$. Then $P_{\text{clean}} \approx 0.925$, so roughly $3{,}000$ sagas/day need at least one compensation or retry — mostly KYC rejection (a business outcome, cheap to compensate because nothing financial happened) and disbursement failure at the bank rail (expensive: funds reserved, account created). Reordering so disbursement is the pivot and notification sits after it as a retriable step means the $3\%$ disbursement failures compensate only reservation and account creation, never a repayment schedule. Sensitivity: if bank-rail success drops to $0.90$ during an outage, $P_{\text{clean}}$ falls to about $0.858$ and compensation traffic roughly doubles to $5{,}700$/day; if each compensation chain costs four service calls, that is about $23{,}000$ extra calls/day, trivial for machines but not for the operations queue if even $1\%$ of compensations need manual repair — $57$ cases/day, a staffing number, not a rounding error.

Edge cases: a compensation can itself fail permanently (the account to refund was closed), so sagas need a dead-letter state with human repair rather than infinite retry. Duplicate delivery of a step command must not double-disburse, so every step and compensation carries an idempotency key derived from saga ID plus step name. Choreography has a specific failure: cyclic event reactions, where service A's compensation event triggers service B to redo work. Orchestration has the mirror failure: orchestrator state loss or a buggy flow version stranding in-flight sagas written by the previous version, so flow definitions must be versioned and old instances drained or migrated.

Decision rules: choreograph only when $k \le 3$, the flow is stable, and nobody will ask "where is instance X stuck?" under incident pressure; orchestrate beyond that, or whenever timers, human approval, or branching appear. Place irreversible steps after the pivot, order cheap-to-compensate steps early, and budget compensation capacity from $1 - \prod p_i$ using measured $p_i$, not hopes. Alert when saga age exceeds, say, three times its p99 completion time, and treat any compensation failure rate above $0.1\%$ of sagas as a paging defect.

### Sources

- [Saga pattern reference](https://microservices.io/patterns/data/saga.html)
- [Temporal durable execution documentation](https://docs.temporal.io/)## Cheat sheet

- Local transactions + compensations; reverse-order undo on failure.
- Choreography: events, decoupled, hard to trace. Orchestration: central state, visible, needs durable orchestrator.
- No isolation: use semantic locks; compensations are business actions, idempotent.
- Put irreversible steps last (after the pivot).

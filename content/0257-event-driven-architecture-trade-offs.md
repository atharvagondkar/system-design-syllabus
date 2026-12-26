---
title: Event-driven architecture trade-offs
group: 13 · Architecture patterns
order: 257
---
# Event-driven architecture trade-offs

## Definition
Event-driven architecture (EDA) organises services around producing and consuming events — immutable facts that something happened (OrderPlaced, PaymentCaptured) — via brokers (Kafka, Pulsar, SNS/SQS, EventBridge) rather than direct request/response calls. Producers do not know consumers; consumers react asynchronously, maintain their own read models, and can be added without changing producers. The trade: temporal decoupling, scalability, and auditability of the event log, against eventual consistency, harder debugging (no single call stack), ordering/duplication handling, and schema governance across teams.

## Intuition
Request/response couples caller and callee in time: both must be up, and the caller waits. Events decouple: the order service publishes OrderPlaced and moves on; billing, fulfilment, notifications, and analytics each consume at their own pace, and a new fraud-check consumer next quarter requires zero producer changes. The system becomes a set of reactions to facts — powerful for workflows spanning many services, treacherous when a user needs an immediate consistent answer.

## Diagram

```
[Service] --event--> [Broker] --> [Consumer A] [Consumer B]
   at-least-once: idempotent consumers; outbox for DB+event atomicity
```

## How it works / Formal theory
**Event design.** Events are facts in past tense, immutable, with event ID, type, timestamp, aggregate ID, version/schema, and payload carrying enough data to be useful (event-carried state transfer) versus thin notifications requiring callback queries (chatty, coupling). Schema registry with compatibility rules (backward/forward) governs evolution; consumers must tolerate unknown fields. Ordering is per-key/partition at best; global ordering is a scalability trap. Delivery is at-least-once in practice: consumers must be idempotent (dedupe by event ID, upsert semantics), and exactly-once is an end-to-end property built from idempotency plus transactional outbox, not a broker checkbox.

**Patterns.** Event notification (thin), event-carried state transfer (fat payloads, consumer autonomy), event sourcing (events as the source of truth, state derived by replay), CQRS read models projected from events, saga/choreography for multi-step workflows (each service reacts and emits next event) versus orchestration (central coordinator — easier to reason about, more coupling). Choreography scales organisationally but workflow logic smears across services; observability via correlation IDs and event lineage tooling is mandatory.

**Operational realities.** Consumer lag is the saturation metric; dead-letter queues with replay tooling handle poison events; schema breaking changes need versioned topics or upcasters; debugging requires tracing event causality across consumers (correlation/causation IDs on every event). Testing shifts to contract tests and event-flow integration tests. Data retention of the log enables replay to rebuild read models or onboard new consumers historically — a superpower with privacy implications (events containing PII retained forever complicate erasure; crypto-shredding or PII-free events with lookup are mitigations).

## Worked example
Hypothetical: e-commerce order flow. Orders publishes OrderPlaced (outbox → Kafka, keyed by order ID for per-order ordering). Consumers: Payments (authorise, emits PaymentAuthorised/Failed), Inventory (reserve), Fulfilment (on payment success), Notifications, Analytics, Fraud (new consumer added later with historical replay for model training). Peak sale: 5,000 orders/s; notifications consumer lags 10 minutes during peak without affecting checkout — temporal decoupling absorbing the spike. Failure drill: Payments down 20 minutes; events accumulate in Kafka (retention 7 days), orders accepted with 'pending payment' state, catch-up on recovery with idempotent consumers preventing double charges. Contrast synchronous chain: checkout availability would be the product of five services' availability and peak coupling would force scaling everything to the sale peak simultaneously.

## Comparisons & trade-offs
| Dimension | Event-driven | Request/response |
|---|---|---|
| Coupling | Temporal + interface decoupling | Caller waits; both must be up |
| Consistency | Eventual; read models lag | Immediate read-your-writes possible |
| Scaling | Consumers scale/lag independently | Whole chain scales to peak together |
| Extensibility | Add consumers freely | Modify callers/integrations |
| Debugging | Causality tracing needed | Single call stack/trace |
| Failure handling | Buffer, replay, DLQ | Timeouts, retries, circuit breakers |
| User-facing queries | Awkward; need read models | Natural fit |

## Failure modes & traps
- **Events as remote procedure calls** (CommandDoX expecting a reply) recreating coupling with worse tooling.
- **Non-idempotent consumers** double-charging on redelivery; at-least-once is the default assumption.
- **Schema anarchy**: producers changing payloads without registry/compatibility checks breaking consumers silently.
- **Choreography spaghetti**: workflow logic invisible across 12 services with no correlation IDs or lineage view.
- **PII in immutable events** retained indefinitely, colliding with erasure obligations.
- **No DLQ/replay tooling**: poison events blocking partitions while engineers improvise.
- **Eventual consistency where users need immediacy** (payment confirmation screen) without UX design for pending states.

## Interview follow-ups
**Q: Choreography or orchestration for sagas?** A: Choreography for loose, evolving reactions across teams; orchestration when the workflow is complex, long-lived, and needs visibility/compensation control in one place. Many systems mix: orchestrated core, choreographed notifications/analytics.

**Q: How do you guarantee no lost events on DB commit?** A: Transactional outbox: write state change and event row in one local transaction, relay publishes to broker. Dual-write without outbox loses or duplicates events on partial failure.

**Q: Ordering guarantees?** A: Per-key/partition ordering (key by aggregate ID) is the scalable unit. Consumers needing global order are usually misdesigned; use sequence numbers and gap handling where order matters.

**Q: Fat or thin events?** A: Fat (event-carried state) for consumer autonomy and replay; thin notifications when data is sensitive or huge, accepting callback coupling. Decide per event with privacy and size in view.

**Q: Debugging a stuck workflow?** A: Correlation/causation IDs on every event, consumer lag dashboards, DLQ inspection, and event lineage search by aggregate ID to reconstruct the causal chain.

## Cheat sheet
- Events = immutable past-tense facts; producers don't know consumers; at-least-once + idempotent consumers.
- Transactional outbox for atomic publish; schema registry with compatibility rules.
- Per-key ordering only; correlation/causation IDs for debugging choreography.
- Consumer lag = saturation; DLQ + replay tooling; retention enables rebuilds (mind PII).
- Choreography vs orchestration by workflow complexity and visibility needs.

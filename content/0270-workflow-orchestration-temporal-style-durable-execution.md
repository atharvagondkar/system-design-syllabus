---
title: Workflow orchestration (Temporal-style durable execution)
group: 13 · Architecture patterns
order: 270
---
# Workflow orchestration (Temporal-style durable execution)

> 13.2 Tenancy, regions & platforms · Priority P1

## Definition

Durable execution is a programming model where a long-running workflow — order fulfilment, payment saga, onboarding pipeline — is written as ordinary code, but the platform persists every step's result in an event history so the workflow survives process crashes, deploys, and weeks of waiting, resuming exactly where it left off. Temporal (descended from Uber's Cadence) is the reference implementation; AWS Step Functions is the managed state-machine cousin. Activities are the units of real side-effecting work; the workflow itself must be deterministic.

## Intuition

Without an orchestrator, a multi-step business process becomes a state machine smeared across database status columns, cron jobs, and queue consumers — and every crash leaves you asking "which steps already happened?" Durable execution inverts this: the code is the state machine, the event history is the journal, and replay reconstructs in-memory state after failure. You write sequential-looking code with sleeps, retries, and branches; the platform makes it crash-proof.

## Diagram

```
[Workflow code] --> [Durable execution engine: event history]
                          |  crash -> replay history, resume at step
                          v
                    [Activities: side effects, retried]
```

## How it works / Formal theory

A workflow execution is an append-only **event history**: WorkflowStarted, ActivityScheduled, ActivityCompleted(result), TimerStarted, SignalReceived, and so on. Workers poll task queues; when a workflow task arrives, the worker **replays** history through the workflow code — activity calls return recorded results instead of re-executing — until it reaches the frontier, then issues new commands. Hence the determinism rule: workflow code must not call `Date.now()`, random, or direct I/O; those go through activities or platform APIs so replay produces identical decisions. Activities execute at-least-once with configurable retry policies:

```
retry delay_n = min(initial_interval x backoff_coefficient^n, max_interval)
typical: initial 1s, coefficient 2.0, max 100s, max attempts or max elapsed
heartbeat: long activities report progress; missed heartbeat -> retry elsewhere
```

Timers are durable: `sleep(30 days)` costs no thread. **Signals** inject external events (payment confirmed, user cancelled); **queries** read current state without mutating. For sagas, each step registers a compensation; on failure the workflow runs compensations in reverse order — the orchestrated alternative to choreography via events. History size is bounded (Temporal warns around 10k events, hard limits higher), so long-lived workflows use **continue-as-new** to start a fresh history carrying forward essential state. Versioning: changing workflow code while executions are in flight requires patch markers so old histories replay through old branches.

## Worked example

Hypothetical: a travel booking saga — reserve flight, charge card, reserve hotel, send confirmation. Each step is an activity with idempotency keys (`booking_id + step`). Charge succeeds, hotel reservation fails after retries: the workflow runs compensations — refund charge, release flight hold — in reverse. If the worker dies mid-charge, replay shows ChargeCard scheduled but not completed; the activity retries with the same idempotency key, and the payment provider deduplicates, so the customer is charged once. A 24-hour "hold expires" timer races the payment signal: whichever event lands first in history wins deterministically. Throughput intuition: a workflow generating ~50 history events at 10,000 bookings/day is trivial; the scaling limit is history persistence and worker polling, sharded by namespace/task queue in Temporal's architecture.

## Comparisons & trade-offs

| Approach | Model | Strengths | Weaknesses |
| --- | --- | --- | --- |
| Temporal-style code | Deterministic replay | Expressive, testable, long timers | Determinism discipline, self-host ops |
| Step Functions | JSON state machine | Managed, visual, AWS-native | Verbose, state size limits, cost per transition |
| Choreography (events) | Each service reacts | Loose coupling, no central point | Hard to trace/debug end-to-end state |
| DB status + cron | Hand-rolled | No new platform | Every edge case is your bug |
| Queue + workers | Task list | Simple for independent jobs | No built-in multi-step state |

## Failure modes & traps

- **Non-deterministic workflow code**: reading clocks/random/DB directly breaks replay with nondeterminism errors — the classic beginner failure.
- **Non-idempotent activities**: at-least-once execution plus a payment call without an idempotency key equals double charges.
- **History bloat**: polling loops inside the workflow instead of timers/signals generate unbounded events; use continue-as-new.
- **Compensation that cannot fail safely**: refunds and releases must themselves be retried and idempotent, and some actions (sent email) have no true inverse — design order so irreversible steps go last.
- **Versioning amnesia**: deploying changed workflow logic against in-flight executions without patching corrupts replay.
- Using an orchestrator for simple request-response work where a function call and a transaction suffice.

## Interview follow-ups

**Q: Orchestration vs choreography for a saga?** A: Orchestration centralises state and compensation logic — easier to audit and debug; choreography decouples services but the overall process exists nowhere. Regulated money flows usually pick orchestration.
**Q: How does replay not re-charge the card?** A: Activity results are recorded in history; replay returns the recorded result without executing. Only unrecorded activities run, and idempotency keys cover the crash-during-activity window.
**Q: Workflow waits 90 days for a document. Cost?** A: A timer and a history row; no thread or connection held. Signal wakes it instantly on upload.
**Q: How do you test workflows?** A: Unit-test with mocked activities and time-skipping test environments; replay production histories against new code in CI to catch nondeterminism before deploy.
**Q: Scaling limits?** A: History write throughput and task-queue polling; shard by tenant, keep activities coarse-grained, continue-as-new for long runners.

## Cheat sheet

- Workflow = deterministic code + persisted event history + replay; activities = side effects, at-least-once, idempotent.
- Durable timers and signals replace cron + status columns.
- Saga: compensations in reverse; irreversible steps last.
- Retry policy: exponential backoff with cap; heartbeats for long activities.
- Continue-as-new bounds history; patch markers version in-flight executions.
- Step Functions = managed state machines; Temporal = code-first, portable, self-hostable.

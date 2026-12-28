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

## Deep dive — derivations, edge cases and decision rules

Durable execution costs scale with history length, and that single fact drives most design choices. A workflow generating $E$ events of average size $b$ bytes stores roughly $E \cdot b$ per execution, and every workflow task that replays from the start pays $O(E)$ CPU unless the platform caches the execution in memory on a sticky worker. Replay cost is why chatty workflows — polling in a loop, signalling per row, fanning out thousands of tiny activities — degrade quadratically in effect: each new event makes every subsequent replay longer. Continue-as-new resets $E$ by carrying only essential state into a fresh history, converting unbounded growth into a bounded working set.

$$\text{history bytes} \approx E \cdot b, \qquad \text{replay cost} = O(E), \qquad E[\text{attempts}] = \frac{1}{1-p}$$

Retry policy has its own arithmetic. If an activity fails independently with probability $p$ per attempt, expected attempts are $1/(1-p)$, but the tail matters more: the probability of needing more than $k$ attempts is $p^k$, and with exponential backoff the elapsed time before success is dominated by the largest delay, so a generous maximum interval trades recovery latency for downstream protection. Correlated failure breaks the independence assumption entirely — if the downstream is down for ten minutes, retries during that window are pure load, and the correct policy is a long backoff cap plus a circuit breaker in the activity, not more attempts. Heartbeats convert unknown activity state into a bounded detection time: with heartbeat interval $h$ and timeout $2h$, a dead worker is detected within about $2h$, at the cost of heartbeat traffic proportional to concurrent long activities.

**Second hypothetical example.** Suppose, hypothetically, a loan-onboarding workflow runs 40,000 times per day, each execution recording 180 history events averaging 400 bytes, for about 72 KB per execution and 2.9 GB of new history daily before replication. Most executions finish within a week, so live history stays near 20 GB — comfortable. Sensitivity check: if a developer adds a polling loop that checks document status every minute instead of waiting on a signal, a three-day wait adds over 4,000 events, history per execution grows twenty-fold, replay after every worker restart becomes visibly slow, and storage for the same 40,000 daily starts balloons past 50 GB per day. Halving activity granularity the other way — merging five small activities into one — cuts events but widens the retry blast radius, because a failure near the end repeats all five steps' side effects unless each is internally idempotent.

Edge cases beyond the familiar list include workflow-ID reuse collisions when a client retries a start request after a timeout and accidentally attaches to a previous, already-completed execution with the same ID. Signals sent before a workflow starts are lost unless signal-with-start semantics are used, a race that appears only under load. Child workflows can be orphaned when a parent completes with a parent-close policy nobody reviewed, leaving compensations that never run. Search attributes with high cardinality, such as raw user IDs, degrade visibility queries and indexing. Determinism can be broken by library upgrades that change map iteration order or by floating-point differences across architectures, so replay tests against recorded histories belong in CI. Compensation steps themselves can partially succeed — a refund issued but its confirmation lost — requiring the same idempotency discipline as forward steps.

Decision rules: if a workflow would generate thousands of events, then restructure with signals instead of polling and continue-as-new at natural boundaries, because history length is the scaling currency. If an activity's side effect cannot be made idempotent, then isolate it behind a deduplication record written before the call, because at-least-once execution is guaranteed. If failure is likely correlated, such as a downstream outage, then cap retries by elapsed time with long backoff rather than by attempt count, because attempts during an outage only add load. If the process is a single request with a database transaction, then skip the orchestrator entirely, because durable execution overhead buys nothing without waits, branches, or compensations.

### Sources
- [Temporal documentation: Workflows](https://docs.temporal.io/workflows)
- [AWS Step Functions Developer Guide](https://docs.aws.amazon.com/step-functions/latest/dg/welcome.html)

## Cheat sheet

- Workflow = deterministic code + persisted event history + replay; activities = side effects, at-least-once, idempotent.
- Durable timers and signals replace cron + status columns.
- Saga: compensations in reverse; irreversible steps last.
- Retry policy: exponential backoff with cap; heartbeats for long activities.
- Continue-as-new bounds history; patch markers version in-flight executions.
- Step Functions = managed state machines; Temporal = code-first, portable, self-hostable.

---
title: Durable execution for agents: checkpoint, resume, idempotency
group: 17 · Latest AI systems design
order: 352
---
# Durable execution for agents: checkpoint, resume, idempotency

> 17.2 Multi-agent systems design · Priority P0

## Definition

**Durable execution** for agents means a run survives process crashes, deploys, and long pauses (including waiting hours for human approval) by checkpointing its state at defined points and resuming from the last checkpoint instead of restarting. **Checkpointing** is persisting enough state — conversation, plan progress, tool results, budget spent — to continue. **Idempotency** ensures that re-executing a step after a crash does not duplicate its side effects: the payment is not charged twice, the email not sent twice. The pattern borrows from workflow engines (Temporal, Azure Durable Functions, AWS Step Functions) applied to agent loops.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| agent step         |     | checkpoint         |     | resume after crash |
|                    | --> | (durable)          | --> |                    |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- idempotency keys ----+
```

## Intuition

An agent run is not a request; it is a long-lived process that spends real money and takes real actions. If it dies at step 37 of 40, restarting from zero wastes the spend and may repeat side effects. But naive resume is also dangerous: the crash may have happened *after* the tool executed but *before* the result was recorded, so the resumer cannot know whether the email was sent. Durable execution is the discipline of making that ambiguity safe — record intent before acting, make actions idempotent, and reconcile on recovery.

## How it works

Structure the run as a sequence of steps, each with a deterministic identity. Before executing a side-effecting step, write an intent record (step ID, tool, arguments hash, idempotency key) to durable storage; execute; then write the result. On recovery, steps with results are skipped (their recorded outputs are replayed into context), steps with intent-but-no-result are reconciled: query the external system by idempotency key to learn whether the action landed, or re-execute with the same key so the provider deduplicates.

```
for step in run:
    if checkpoint has result(step.id): replay result; continue
    write intent(step.id, idempotency_key = hash(run_id, step.id))
    result = execute(step, idempotency_key)
    write result(step.id, result)   # atomic with budget/state update
```

**What to checkpoint:** message history or a pointer to it, plan and step cursor, tool results, budget consumption, pending approvals, and model/tool versions (resuming with a different model mid-run can change behaviour; pin versions per run). **Checkpoint granularity** trades overhead against rework: every step is safest and usually cheap relative to model-call latency; checkpointing only at phase boundaries risks repeating expensive work. **Determinism caveat:** replaying recorded tool results is exact, but re-calling the model is not — so checkpoint model outputs too, and treat the log of decisions as the source of truth. Human-in-the-loop pauses are just checkpoints with a wake-up condition: persist state, release the worker, resume on approval event or timeout. Timers, retries with backoff, and compensation actions (undo steps in reverse order, saga-style) complete the toolkit.

Storage choices: a relational database for run/step tables with transactional updates is the boring correct default; event sourcing (append-only run log) suits audit-heavy domains. Either way, the checkpoint write and the budget decrement should be atomic, or crashes leak budget.

## Worked example

Hypothetical: an agent processes a 200-document compliance review over 3 hours, costing $18 in model calls, with two human approval gates. Without durability, a deploy at hour 2.5 restarts the run: another $15 and approvals re-requested. With per-step checkpoints, resume replays recorded results and continues from the current document; lost work is at most the in-flight step. The dangerous step is "file the report in the regulator portal" — intent recorded with idempotency key `run_812:file_report`; crash after submission but before recording the confirmation. On recovery, the system queries the portal by that key, finds the filing, records the confirmation, and does not file twice. Hypothetical numbers, standard mechanics: this is exactly how payment systems survive crashes.

## Comparisons & trade-offs

| Approach | Crash recovery | Side-effect safety | Complexity |
|---|---|---|---|
| Restart from scratch | Lose all progress | Repeats side effects | Trivial |
| Checkpoint state, naive resume | Resume mid-run | Ambiguous in-flight step may duplicate | Moderate |
| Intent log + idempotency keys | Resume + reconcile | Exactly-once effect where providers support keys | Higher, needs provider cooperation |
| Workflow engine (Temporal etc.) | Durable timers, retries, signals built in | Activities still need idempotency | Adopt engine; replay-determinism rules |
| Event-sourced run log | Full audit + rebuild | Same idempotency requirement | Storage and replay tooling |

## Failure modes & traps

- **Checkpoint after the side effect only:** the crash window between acting and recording is where duplicates are born; record intent first.
- **Non-idempotent tools without keys:** if the provider cannot deduplicate or be queried, design a reconciliation check or a human confirmation for that step.
- **Resuming with changed model/prompt versions:** behaviour shifts mid-run; pin versions in the checkpoint.
- **Checkpointing the conversation but not budget/plan:** resumed run overspends or redoes completed phases.
- **Unbounded checkpoint growth:** long runs accumulate large histories; store references and summaries, archive completed runs.
- **Assuming exactly-once delivery:** queues and webhooks are at-least-once; dedupe on event IDs at resume triggers too.

## Interview follow-ups

**Q: How do you handle crash-after-action-before-record?** A: Intent record plus idempotency key before acting; on recovery, query by key or re-execute with the same key so the provider dedupes. Never blindly re-run.

**Q: Build on Temporal or hand-roll?** A: Use a workflow engine when runs are long, timer/approval-heavy, or numerous — durability is its whole job. Hand-roll only for short runs where a step table suffices.

**Q: What exactly goes in a checkpoint?** A: Step cursor, recorded model/tool outputs, plan state, budget spent, pending approvals, pinned model/prompt/tool versions.

**Q: How do approval pauses work durably?** A: Checkpoint, release compute, wait on a signal with a timeout; approval or expiry resumes the run from stored state.

**Q: How do you undo a partially completed run?** A: Saga compensations: each side-effecting step defines its inverse (cancel, refund, delete draft), executed in reverse order on abort.

## Deep dive — derivations, edge cases and decision rules

### Choosing checkpoint frequency from failure rates

Checkpointing is insurance with a premium. Let a checkpoint cost $C$ seconds (serialise, write, fsync or commit), let failures arrive as a Poisson process with mean time between failures $M$, and let checkpoints be taken every $\tau$ seconds of work. Expected overhead per unit time is roughly the premium rate $C/\tau$ plus expected rework: a failure loses on average $\tau/2$ of work, and failures occur at rate $1/M$, giving

$$f(\tau) = \frac{C}{\tau} + \frac{\tau}{2M}, \qquad \tau^{*} = \sqrt{2CM}$$

This is the classic Young/Daly result. With $C = 0.2$ seconds for a database commit and $M = 6$ hours between process losses, $\tau^{*} = \sqrt{2 \times 0.2 \times 21600} \approx 93$ seconds. Agent steps usually take longer than that, so checkpointing every step is near-optimal; the formula bites when state is huge (multi-megabyte histories make $C$ seconds-scale) or when steps are sub-second tool calls. Storage grows linearly if each checkpoint snapshots full history: $n$ steps of average history $H$ is $nH$ bytes, versus $H + n \cdot \delta$ for incremental deltas of size $\delta$ — gigabytes versus megabytes on long runs.

Ambiguity probability also has a shape: the dangerous window is the interval between side effect and result record. If that window is $w$ seconds per step and crashes arrive at rate $1/M$, the chance a given step is caught ambiguous is about $w/M$, tiny per step but multiplied across thousands of steps and runs it becomes a weekly event, so reconciliation must be automated.

### Second example: procurement agent placing orders

Hypothetical: an agent assembles purchase orders across 40 suppliers over two days, pausing for finance approval on orders above USD 5,000. Each supplier step costs about USD 0.90 in model and tool calls. Per-step checkpoints cost 150 ms and a few kilobytes of delta. A deploy kills the process at supplier 31: resume replays 30 recorded results, re-executes only the in-flight step, and loses under a dollar of work. The ambiguous step is "submit order to supplier 31": intent and idempotency key were recorded before submission, so recovery queries the supplier portal by key, finds order confirmation, and proceeds without a duplicate purchase order.

Sensitivity: checkpoint only every 10 steps instead, and the same crash redoes up to 9 supplier steps — about USD 8 and, worse, re-sends 3 approval requests that finance already answered, because approvals were not yet durable. Conversely, snapshot the full 2 MB conversation at every step for 10,000 daily runs of 40 steps: storage churn is $10000 \times 40 \times 2$ MB $= 800$ GB per day of writes, versus roughly 8 GB with 20 KB deltas. Frequency is cheap; snapshot size is not.

### Edge cases recovery must survive

- **Key expiry at the provider:** idempotency keys retained 24 hours do not protect a run resumed after a three-day approval pause; re-check state by business identifier before resubmitting.
- **Non-deterministic replay:** workflow code that reads the clock or a random source during replay diverges from recorded history; inject time and randomness as recorded inputs.
- **Schema drift mid-run:** a checkpoint written by version 12 resumed by version 13 with renamed fields; version checkpoints and migrate explicitly.
- **Approval arriving twice:** duplicate webhook deliveries resume a run twice; dedupe on event ID inside the same transaction that advances state.
- **Compensation failure:** the undo step itself fails (refund API down), leaving a half-undone saga; compensations need their own retries and an operator queue.

### Decision rules

- If step duration exceeds $\sqrt{2CM}$ for your checkpoint cost and failure rate, then checkpoint every step; below that, batch checkpoints at phase boundaries.
- If a side effect cannot be queried or deduplicated by key, then gate it behind human confirmation or design a reconciliation check before automating it.
- If expected pause duration exceeds provider idempotency-key retention, then store business identifiers and verify state on resume instead of trusting the key.
- If checkpoint deltas exceed roughly 100 KB per step, then store references to artefacts rather than embedding them in state.
- If runs routinely span deploys or approvals, then adopt a workflow engine; hand-rolled resume logic fails on timers and signals first.

### Sources

- [Temporal documentation — Durable execution](https://docs.temporal.io/durable-execution)
- [Stripe API documentation — Idempotent requests](https://docs.stripe.com/api/idempotent_requests)

## Cheat sheet

- Intent before action, result after; reconcile ambiguous steps by idempotency key.
- Replay recorded outputs; never re-call the model for completed steps.
- Checkpoint: cursor, outputs, plan, budget, approvals, pinned versions — atomically.
- Approval pause = checkpoint + signal + timeout.
- At-least-once everywhere; dedupe on IDs.
- Long/approval-heavy runs: workflow engine; short runs: step table.

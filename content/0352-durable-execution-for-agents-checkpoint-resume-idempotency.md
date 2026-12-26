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

## Cheat sheet

- Intent before action, result after; reconcile ambiguous steps by idempotency key.
- Replay recorded outputs; never re-call the model for completed steps.
- Checkpoint: cursor, outputs, plan, budget, approvals, pinned versions — atomically.
- Approval pause = checkpoint + signal + timeout.
- At-least-once everywhere; dedupe on IDs.
- Long/approval-heavy runs: workflow engine; short runs: step table.

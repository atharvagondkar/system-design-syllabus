---
title: MCP long-running tasks and progress/cancellation semantics
group: 17 · Latest AI systems design
order: 338
---
# MCP long-running tasks and progress/cancellation semantics

## Definition
MCP long-running tasks (in 2026-07-28 an extension, `io.modelcontextprotocol/tasks`, SEP-2663, with poll-based `tasks/get` and `tasks/update`; change notifications move to `subscriptions/listen`) extend tool calls beyond request-response: a call returns a task handle, the work proceeds asynchronously, and the client polls or receives progress notifications, fetches the result when complete, or cancels. Progress reporting (fraction complete, status message), cancellation semantics (cooperative, best-effort, with defined states), and result retention/expiry are the design surface. This pattern serves operations lasting seconds to hours — builds, data jobs, research, media generation — that cannot hold an HTTP request or model turn open.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| tools/call submit  |     | task handle +      |     | progress / result  |
|                    | --> | worker             | --> | (TTL)              |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- cancel cooperatively ----+
```

## Intuition
Synchronous tool calls force a bad choice for slow work: block the conversation, time out and lose the result, or lie about completion. Tasks turn a tool call into a job ticket: submit, get a handle, check back, cancel if needed. The hard parts are the same as any job system — state machine, idempotent submission, cancellation honesty, and not leaking resources when clients disappear.

## How it works / Formal theory
Lifecycle states: submitted/working → input_required (needs user/model input, MRTR-style) → completed | failed | cancelled, with timestamps and status messages. Submission returns task ID immediately; client polls with backoff or subscribes to notifications/streaming updates where transport allows. Progress: monotonic fraction or step counts plus human-readable message; progress is advisory — clients must handle stalls and missing updates.

```
tools/call (long) -> { task_id, status: working }
poll task_id      -> { status: working, progress: 0.4, message: "encoding" }
                  -> { status: completed, result: {...} }  (retained TTL)
cancel task_id    -> cooperative stop; status: cancelled (or completed if raced)
idempotency: client key on submission; duplicate submit returns same task
```

Cancellation is cooperative: server signals workers, checks at safe points, releases resources, and reports cancelled only when actually stopped; a task may complete despite a cancel request if it passed the point of no return — semantics must say so. Timeouts: per-task deadlines, client disconnect does not implicitly cancel (explicit policy choice), orphan reaping for abandoned tasks. Result storage: results retained for a stated TTL, large artefacts by reference (URI) not inline. Authorisation: task IDs are unguessable and bound to the submitting identity; polling/cancelling another user's task is denied. Resource governance: per-user concurrency quotas, queue priorities, cost budgets, and backpressure (reject submission with retry guidance when saturated rather than accepting unbounded work).

Interaction with the model: hosts decide whether to wait, continue conversation and notify on completion, or spawn follow-up turns; task completion events must not inject untrusted instructions — results are data.

## Worked example
Hypothetical: a video-generation MCP tool takes 3-8 minutes. Submission with idempotency key returns a task ID in 200 ms; the host shows progress from notifications (queued → rendering 40% → encoding) and lets the user keep chatting. The user cancels one generation; the server stops the render worker within seconds, releases the GPU slot, and marks cancelled; no charge beyond elapsed compute per policy. A duplicate submission from a retried host request returns the original task instead of rendering twice. Completed result is a signed URL retained 7 days, with metadata inline. Quotas: 3 concurrent tasks per user, queue position exposed when saturated.

Scheduling fairness matters when tasks compete for scarce resources such as GPUs or paid API quotas: priority classes, per-tenant fair queuing, and preemption policy for low-priority work keep one user's batch from starving interactive tasks. Observability per task — queue wait versus execution time, progress history, cost consumed — lets operators distinguish slow work from stuck work and price the service honestly. Result delivery should support partial artefacts for streaming-style outputs, with clear marking of incomplete results if the task later fails. Retention and privacy rules apply to task inputs and results alike, including deletion on user request and redaction in logs.

## Comparisons & trade-offs
| Pattern | Wins when | Loses when |
|---|---|---|
| Synchronous call | sub-second tools | timeouts, blocked conversation |
| Task + polling | simple clients, stateless servers | polling load, latency to notice |
| Task + notifications/SSE | timely progress | connection management |
| Webhook callback | server-to-server | host reachability, auth |
| Fire-and-forget | no result needed | no accountability |
| Cooperative cancellation | clean resource release | stop latency, partial work |

## Failure modes & traps
Task IDs guessable or unbound to identity, leaking others' results. Cancellation reported but work (and billing) continues. No idempotency on submission, so retries duplicate expensive jobs. Results retained forever or deleted before clients fetch. Progress that goes backwards or stalls silently with no heartbeat/ETA honesty. Unbounded queues accepting work that will time out before starting. Completion notifications treated as trusted instructions by the host.

## Interview follow-ups
**Q: Client disconnects mid-task?** A: Policy choice stated upfront: task continues to completion with retained result, or cancels after grace period; never ambiguous.
**Q: Cancel races completion?** A: Atomic state transition decides; report the true terminal state, charge per stated policy.
**Q: Polling load at scale?** A: Backoff with jitter, notifications where possible, cheap status endpoint separate from result fetch.
**Q: Task needs user input midway?** A: input_required state with schema (MRTR); resume on response, timeout if abandoned.
**Q: Prevent queue flooding?** A: Per-identity concurrency/rate quotas, admission control with retry guidance, priority lanes.

## Deep dive — derivations, edge cases and decision rules

### Polling load and queueing delay, derived

A task system has two independent capacity questions: how much status traffic clients generate, and how long work waits for workers. For $N$ active tasks polled every $\Delta$ seconds, status load is simply

$$
\lambda_{\mathrm{poll}}=\frac{N}{\Delta},\qquad \text{mean detection lag}\approx\frac{\Delta}{2}
$$

for completions uniformly distributed between polls. Queueing is less forgiving. With arrival rate $\lambda$, mean service time $1/\mu$ per worker and $c$ workers, utilisation $\rho=\lambda/(c\mu)$ must stay below 1, and waiting time grows sharply as $\rho$ approaches 1, roughly like $1/(1-\rho)$ in simple models. Admission control exists because accepting a task whose expected queue wait already exceeds its deadline converts a clean rejection into a late failure that also consumed storage and user hope. Progress reporting interacts with both: frequent progress updates are cheap individually, yet a worker emitting updates every second for thousands of tasks creates the same aggregation problem as polling, just server-initiated. Under the 2026-07-28 tasks extension, `tasks/get` polling is the baseline and change notifications move to `subscriptions/listen`, so designs should assume polling works and treat notifications as an optimisation.

### A genomics pipeline at two arrival rates

Suppose a hypothetical sequencing-analysis tool takes a mean of 25 minutes per sample on a pool of 200 workers. Capacity is $200/25$ samples per minute, or 480 per hour. At 380 arrivals per hour, $\rho = 380/480 \approx 0.79$, queues are noticeable but stable. Sensitivity is nonlinear: a 20% arrival increase to 456 per hour pushes $\rho$ to 0.95, where small bursts create long waits, and at 500 per hour the queue grows without bound until deadlines start failing tasks that should have been rejected at submission. Polling tells a parallel story: 5,000 active tasks polled every 30 seconds generate about 167 status requests per second with mean completion-detection lag near 15 seconds, acceptable for 25-minute jobs; polling every 5 seconds raises that to 1,000 requests per second to save about 12 seconds of lag nobody values. Backoff that lengthens $\Delta$ as tasks age, plus jitter to avoid synchronised polls after a deploy, keeps status traffic proportional to information gained.

### Semantics that bite after launch

Cancellation that reports success before workers actually stop creates billing and resource disputes, so terminal states must reflect reality, including the race where completion wins. A task stuck in `input_required` because the user closed the host needs an expiry that releases its worker reservation, or abandoned prompts become a denial-of-service on your own pool. Result retention is a privacy decision as much as a storage one: retaining inputs and artefacts for a stated TTL, with deletion on request, beats indefinite logs. Progress fractions that move backwards when a retry restarts a stage erode trust; report stage and attempt alongside fraction. Idempotency keys need a retention window at least as long as client retry behaviour, otherwise a late duplicate submits a second expensive job. Per-identity quotas must count queued plus running work, or one tenant floods the queue while staying under a running-only limit.

### Admission and polling rules

- If forecast $\rho$ exceeds about 0.85 for a sustained window, then add workers, shed low-priority load, or reject at submission with retry guidance.
- If mean task duration is over ten minutes, then poll intervals under 30 seconds need explicit justification in detection-lag value.
- If cancellation cannot stop work within a stated bound, then say so in the tool description and charge only for elapsed work per policy.
- If a task waits for input beyond its expiry, then transition it to a terminal state and release reserved capacity automatically.
- If results contain sensitive data, then bind task IDs to the submitting identity, use unguessable IDs, and expire artefacts on the published TTL.

### Sources
- [The 2026-07-28 MCP specification announcement](https://blog.modelcontextprotocol.io/posts/2026-07-28/)
- [Model Context Protocol architecture overview](https://modelcontextprotocol.io/docs/draft/learn/architecture)

## Cheat sheet
- Submit → task handle → progress → terminal state; results retained with TTL.
- Cancellation cooperative and honest; races resolve to true terminal state.
- Idempotent submission; task IDs unguessable and identity-bound.
- Quotas and admission control; reject early rather than queue forever.
- Large results by reference; completion events are data, not instructions.

## Primary sources


- Model Context Protocol, Architecture overview (host/client/server, `server/discover`, deprecations): https://modelcontextprotocol.io/docs/draft/learn/architecture
- Model Context Protocol Blog, The 2026-07-28 Specification (stateless core, MRTR, Tasks extension, CIMD/DCR, deprecations): https://blog.modelcontextprotocol.io/posts/2026-07-28/

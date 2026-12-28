---
title: Agent state persistence and session design
group: 17 · Latest AI systems design
order: 364
---
# Agent state persistence and session design

> 17.3 Agent harness, context & memory engineering · Priority P1

## Definition

**Agent state persistence** is how an agent's working data — conversation, task progress, plan, tool results, files, memory — is stored across turns, pauses, crashes, and sessions. **Session design** defines the boundaries and identity of an interaction: what a session contains, how it is keyed (user, tenant, thread), how long it lives, and how concurrent sessions interact. Together they decide whether an agent is a stateless responder or a continuing collaborator that can pause for approval on Tuesday and resume on Thursday.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| session request    | --> | agent state store  | --> | resume / replay    |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- expiry + deletion ----+
```

## Intuition

The model itself is stateless; every appearance of continuity is state the harness stores and replays into context. That makes state design the agent's memory architecture, with the same questions as any distributed system: what is the source of truth, what is derived (context assembly), what is cached, what expires, and what happens when two writers collide. Teams that treat state as "the chat history in a table" discover the gaps at the first crash, the first multi-device user, or the first compliance deletion request.

## How it works

**State categories.** (1) Conversation history: messages, tool calls/results — append-only log, the replayable record. (2) Task/run state: plan, step cursor, budget, pending approvals — mutable, checkpointed for resume. (3) Artefacts: files, drafts, generated outputs — object storage with references in state. (4) Long-term memory: episodic/semantic stores, separate lifecycle. (5) Configuration: model/prompt/tool versions pinned per session for reproducibility.

**Session identity and lifecycle.** Session keyed by tenant + user + thread; created on first message, resumed across devices, expired by TTL or explicit close, archived for audit. Concurrent access — user on phone and laptop, or an agent run plus a human edit — needs optimistic concurrency (version checks) or single-writer leasing per session.

**Storage shape.** Relational tables for sessions/runs/steps with transactional updates are the default; the message log can be rows or an event stream; large artefacts go to object storage. Context is *derived* from state each turn by assembly and compaction — never store the assembled context as truth, or you cannot re-derive it when prompts change.

```
session = {id, tenant, user, thread, version, created, expires, pinned_versions}
run     = {id, session_id, status, plan, cursor, budget_spent, checkpoint}
log     = append-only messages/tool events (source of truth for replay)
context = assemble(state) each turn   # derived, disposable
write rule: compare-and-swap on version; checkpoint atomically with budget update
```

**Privacy and compliance:** state contains user data — encryption at rest, tenant isolation on every query, retention policies, export and deletion that actually cascades to logs, artefacts, and memory stores. **Recovery:** resume from checkpoint after crash; reconcile in-flight tool calls via idempotency keys; mark sessions whose pinned model version is retired and migrate deliberately.

## Worked example

Hypothetical: a procurement agent runs multi-day sourcing tasks. A session holds the thread; each run checkpoints plan cursor and budget after every step; supplier documents live in object storage referenced from state; approvals pause runs for up to 72 hours. A user opens the session on a second device while a run is active: version checks prevent the stale client from overwriting progress, and the UI shows run status from state rather than local memory. Storage arithmetic, hypothetical: 10,000 sessions × 200 messages × ~1 KB average = 2 GB of log — trivial; the artefacts dominate at 10,000 × 20 MB = 200 GB in object storage, which is why artefacts never live in the session row. Deletion request for one tenant cascades: sessions, logs, artefacts, memory entries — verified by a deletion audit query.

## Comparisons & trade-offs

| State approach | Resume after crash | Audit/replay | Complexity | Fit |
|---|---|---|---|---|
| Stateless, client holds history | Client-dependent | Poor | Low | Simple chat widgets |
| Session row with JSON blob | Yes, coarse | Weak | Low–moderate | Prototypes; contention risk |
| Relational runs/steps + append-only log | Yes, per-step | Strong | Moderate | Production agents |
| Event-sourced state | Yes, rebuild anytime | Strongest | Higher | Regulated/audit-heavy |
| Workflow-engine state | Built-in durability | Engine-provided | Adopt engine | Long, approval-heavy runs |

## Failure modes & traps

- **Assembled context as truth:** storing the prompt instead of state prevents re-derivation and bakes in compaction loss.
- **No concurrency control:** two clients or a run plus human edit overwrite each other; version checks or single-writer leases.
- **Artefacts in the database row:** session records balloon; object storage with references.
- **Deletion that misses copies:** logs, artefacts, embeddings, and memory retain deleted user data; cascade and audit.
- **Unpinned versions:** resuming an old session with new model/prompt changes behaviour silently; pin and migrate deliberately.
- **Sessions that never expire:** unbounded growth and stale context; TTLs, archival, and compaction policies.

## Interview follow-ups

**Q: What is the source of truth for an agent session?** A: The append-only log plus checkpointed run state; context is derived per turn and disposable.

**Q: How do you handle concurrent access to a session?** A: Optimistic concurrency with version checks, or single-writer lease per active run; stale writers get a conflict, not silent overwrite.

**Q: Where do files and artefacts live?** A: Object storage, referenced from state — never inside session rows.

**Q: How does a paused approval resume days later?** A: Checkpointed run state with pinned versions; approval event resumes from cursor, budget intact.

**Q: How do you honour deletion requests?** A: Cascading delete across sessions, logs, artefacts, memory, and embeddings, with an audit check that nothing remains.

## Deep dive — derivations, edge cases and decision rules

### Checkpoint granularity is a write-amplification dial

Persisting agent state after every step buys crash recovery at a price set by state size and step rate. If a run checkpoints a state blob of $S$ bytes at each of $n$ steps, naive full-snapshot storage writes

$$
W_{\text{full}} = nS, \qquad W_{\text{delta}} = S + \sum_{i=1}^{n} \delta_i
$$

where $\delta_i$ is the per-step change. For $S=2$ MB of accumulated plan, tool results, and file references over $n=200$ steps, full snapshots write 400 MB per run; deltas averaging 20 KB write about 6 MB — a 66-fold difference that decides whether checkpointing is a rounding error or a storage line item. Retention multiplies again: keeping every checkpoint for time-travel debugging costs $nS$ per run retained, while keeping only the latest plus periodic snapshots costs a small multiple of $S$. Replay cost runs the other way. Rebuilding context from an append-only log of $M$ messages costs token processing proportional to $M$ unless compaction checkpoints cache the summary; the classic compromise is snapshot-plus-tail, where resume loads the last compacted state and replays only events since. Session TTL interacts with all of this: state retained for a 90-day resume window across $U$ users scales as $U \times S$, so expiry policy is capacity policy.

### A second example: long-running coding sessions

Hypothetical: a coding agent service runs 5,000 concurrent sessions, each checkpointing after every tool call, averaging 60 calls per session-hour and a 1.5 MB serialised state including diffs and test output references. Full snapshots would write $5{,}000 \times 60 \times 1.5$ MB $= 450$ GB per hour into the state store, saturating write throughput and inflating replication lag. Switching to delta checkpoints averaging 30 KB cuts that to about 9 GB per hour, and keeping only the latest checkpoint plus one snapshot per 15 minutes bounds retained storage near $5{,}000 \times 1.5 \times 5 \approx 37.5$ GB. Sensitivity: if test outputs are stored inline instead of as object references and state balloons to 12 MB, retained storage jumps eightfold to roughly 300 GB and resume latency follows, because deserialising state becomes the bottleneck. The same arithmetic in reverse shows why artefact externalisation matters more than database choice at this scale.

### Consistency and lifecycle traps

The dangerous failures are quiet ones. A checkpoint written non-atomically with the budget counter lets a crash resurrect a run with spent budget forgotten, enabling double-spend on resume. In-flight tool calls are ambiguous after a crash — did the payment execute? — and only idempotency keys plus a reconciliation query resolve it; blind retry duplicates side effects. Schema evolution bites when a deploy changes state shape while week-old sessions resume into new code that misreads old fields; versioned state with explicit migration, or pinning sessions to code versions, is mandatory. Concurrent writers — phone and laptop, human edit and agent run — need compare-and-swap on a version field, else last-writer-wins silently discards work. Deletion requests that miss checkpoint history, compaction summaries, or embedding indexes leave personal data recoverable long after the session row is gone.

### Decision rules

- If $nS$ per run exceeds a few tens of megabytes, then use delta checkpoints or snapshot-plus-tail rather than full snapshots per step.
- If a step has external side effects, then checkpoint intent before execution and outcome after, keyed by an idempotency token.
- If sessions can outlive a deploy, then version the state schema and migrate or pin; never let new code guess at old blobs.
- If two clients can write one session, then require compare-and-swap on version and surface conflicts instead of overwriting.
- If retention exceeds the resume window users actually use, then shorten TTL or archive to cheaper storage; measure resume-age distribution first.

### Sources

- [LangGraph checkpointers](https://docs.langchain.com/oss/javascript/langgraph/checkpointers)
- [LangGraph interrupts](https://docs.langchain.com/oss/javascript/langgraph/interrupts)

## Cheat sheet

- State categories: log, run checkpoint, artefacts, memory, pinned versions.
- Context is derived; log + checkpoint are truth.
- Session keyed by tenant/user/thread; TTL, archival, concurrency control.
- Artefacts in object storage; references in state.
- Tenant isolation and cascading deletion are design requirements.
- Pin model/prompt/tool versions per session.

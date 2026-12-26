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

## Cheat sheet

- State categories: log, run checkpoint, artefacts, memory, pinned versions.
- Context is derived; log + checkpoint are truth.
- Session keyed by tenant/user/thread; TTL, archival, concurrency control.
- Artefacts in object storage; references in state.
- Tenant isolation and cascading deletion are design requirements.
- Pin model/prompt/tool versions per session.

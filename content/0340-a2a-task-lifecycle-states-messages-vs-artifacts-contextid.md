---
title: A2A task lifecycle: states, messages vs artifacts, contextId
group: 17 · Latest AI systems design
order: 340
---
# A2A task lifecycle: states, messages vs artifacts, contextId

## Definition
A2A task lifecycle defines the states a delegated unit of work moves through — in A2A 1.0 spelled `TASK_STATE_SUBMITTED`, `TASK_STATE_WORKING`, `TASK_STATE_INPUT_REQUIRED`, `TASK_STATE_AUTH_REQUIRED`, `TASK_STATE_COMPLETED`, `TASK_STATE_FAILED`, `TASK_STATE_CANCELED`, `TASK_STATE_REJECTED` (0.x used hyphenated names such as `input-required`) — and the distinction between messages (conversational turns) and artefacts (deliverable outputs), all grouped by contextId for multi-turn collaboration. Precise lifecycle semantics let clients build reliable UX and automation on top of opaque agents whose internal progress they cannot see.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| submitted          |     | working / input-   |     | completed/failed/c |
|                    | --> | required           | --> | anceled            |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- contextId groups tasks ----+
```

## Intuition
A task is a ticket with a status board. Messages are the discussion thread on the ticket; artefacts are the attached deliverable. Context is the project folder grouping related tickets and discussion. Confusing these — treating a chatty status message as the deliverable, or starting a new context for every follow-up — breaks clients that need to track, resume, and audit delegated work.

## How it works / Formal theory
States and transitions:

```
submitted -> working -> completed | failed | canceled | rejected
working -> input-required -> working   (clarification loop)
working -> auth-required -> working    (credential/consent needed)
terminal: completed, failed, canceled, rejected (no further transitions)
task: { id, contextId, status: {state, message?, timestamp},
        artifacts: [...], history: [messages] }
```

Messages have roles (user/agent), parts (text, file, data), and optionally reference tasks/artefacts. Artefacts have IDs, names, descriptions, and parts; they may stream incrementally (append chunks) for long deliverables. ContextId groups tasks and messages into one collaboration: follow-up messages with the same contextId let the agent use prior conversation; a new contextId starts fresh. Clients must not assume context implies shared state beyond what the agent declares — opacity again — but should reuse context for related work and start new contexts for unrelated or sensitive work to bound data sharing.

Idempotency and concurrency: message sends may carry client-generated IDs to dedupe retries; multiple tasks can run in one context; cancellation is a request the agent honours cooperatively, with terminal state reported truthfully. History: servers may return message history with tasks (capability-declared), with retention limits. Errors: failed tasks carry a status message explaining failure class (invalid input, upstream error, policy refusal as rejected) so clients can decide retry vs escalate. Auth-required pauses work until credentials/consent arrive out of band, rather than failing.

## Worked example
Hypothetical: a travel-planning agent delegates flight research. Task 1 in context C: submitted → working → input-required ("aisle or window, and is a red-eye acceptable?") → client answers → working → completed with artefact: ranked itinerary JSON plus summary message. Client then sends a follow-up in context C ("same trip, add hotels near the venue") creating Task 2 that reuses trip constraints without resending them. A third request with a new context starts an unrelated trip, preventing constraint bleed. One delegated task is canceled when the user changes plans; the agent confirms canceled state and partial artefacts are marked incomplete. Audit log reconstructs who asked what, which artefacts were delivered, and final states per task.

Retention and privacy cut across the lifecycle: history and artefacts may contain sensitive data, so servers declare retention, support deletion, and avoid echoing full history by default. Large artefacts are delivered by reference with signed, expiring URLs rather than inline payloads, and artefact metadata (media type, size, checksum) lets clients verify integrity before use. Task lists and filtering APIs help clients reconcile after crashes — listing non-terminal tasks for a context is the recovery path when a client loses local state. Metrics per state (time in working, input-required frequency, failure classes) reveal whether an agent's skills match its card's promises.

Clients should also render state transitions incrementally rather than waiting for terminal states, because visible progress — working, waiting for input, delivering artefacts — is what makes long delegation tolerable in interactive products.

## Comparisons & trade-offs
| Concept | Purpose | Lifetime | Client handling |
|---|---|---|---|
| Message | conversation, clarification, status | turn | display, answer input-required |
| Artefact | deliverable output | task + retention | validate, store, cite |
| Task | unit of work with lifecycle | until terminal + retention | poll/stream, cancel, budget |
| Context | grouping related tasks/messages | collaboration | reuse for follow-ups, new for isolation |
| History | prior messages in task/context | server retention policy | request explicitly, cap size |

## Failure modes & traps
Treating status messages as artefacts, so automation consumes chatter as deliverables. New context per message, forcing agents to re-ask constraints; or one eternal context leaking sensitive data across unrelated work. Polling terminal tasks forever, or assuming completed means correct — validate artefacts. Cancellation assumed instant while agent keeps spending. Input-required with no timeout, tasks hanging indefinitely. History growth unbounded, blowing response sizes and privacy retention.

## Interview follow-ups
**Q: Message vs artefact?** A: Messages converse; artefacts deliver. Automation consumes artefacts; humans read both.
**Q: When reuse contextId?** A: Follow-ups needing prior constraints; new context for unrelated/sensitive work to bound sharing.
**Q: Task stuck in working?** A: Heartbeat/status timestamps, client timeout policy, cancellation, escalation path.
**Q: Auth-required vs failed?** A: Auth-required is resumable pause for credentials/consent; failed is terminal.
**Q: Duplicate message send on retry?** A: Client message IDs with server dedupe; task creation idempotent per key.

## Deep dive — derivations, edge cases and decision rules

### State dwell time is the real lifecycle metric

The named states, from `TASK_STATE_SUBMITTED` through working, input-required and auth-required to the terminal completed, failed, canceled and rejected, matter less as labels than as dwell-time buckets. Total task latency decomposes as

$$
T_{\mathrm{task}}=T_{\mathrm{queued}}+T_{\mathrm{working}}+n_{\mathrm{input}}\,T_{\mathrm{wait,human}}+n_{\mathrm{auth}}\,T_{\mathrm{wait,auth}}
$$

where the human and auth waits are outside the agent's control yet dominate wall-clock time. Measuring each term separately prevents two classic misdiagnoses: blaming an agent for slowness caused by unanswered clarifications, and excusing a slow agent because clarifications hide its working time. History growth has its own arithmetic. If each message averages $m$ bytes and a context accumulates $k$ messages across tasks, returning full history costs $k m$ per fetch, quadratic in conversation length across repeated fetches. Artefacts should not ride along in that growth: they are deliverables with identity, media type and retention, fetched deliberately, while messages are the negotiation that produced them. ContextId is the grouping key that makes this accounting possible, and also the privacy boundary that decides which prior messages an agent may legitimately reuse.

### Mortgage underwriting with clarification loops

Take a hypothetical lender delegating income verification to a specialist agent. A task enters working, then input-required asking for a missing payslip, then working again, then auth-required while the applicant consents to a bank-data pull, and finally completes with an artefact containing the verified income figure and evidence references. Suppose median working time is 4 minutes, each input round waits a median of 3 hours for the applicant, and 35% of tasks need one round while 10% need two. Expected human wait is $(0.35+0.10)\times 3$ hours if those are probabilities of at least one and at least two rounds, about 1.35 hours, dwarfing the 4 minutes of agent work. Sensitivity: cutting clarification need by pre-validating documents before delegation, say to 15% and 3%, reduces expected wait to roughly 0.54 hours, a bigger product win than halving agent working time. Reusing the same contextId for a follow-up affordability task lets the agent reuse verified income; starting a fresh context for a different applicant is not tidiness but a confidentiality requirement, since constraint bleed here means leaking one person's finances into another's assessment.

### Lifecycle traps in production

Clients that treat a status message as the deliverable will automate on chatter, so artefact presence, not message tone, should trigger downstream steps. Input-required without expiry leaves tasks and their reserved resources hanging; auth-required needs the same discipline plus a clear resumption path. Cancellation is cooperative, so a client that immediately starts a replacement task may pay for two agents working the same problem unless it waits for the terminal state or accepts the overlap cost explicitly. Rejected and failed must stay distinct, because rejection signals policy or scope refusal where retrying unchanged is pointless, while failure may be transient. History returned by default can leak sensitive prior turns into logs and prompts; request it explicitly, cap it, and redact. Artefact streaming with append semantics needs chunk identity, or a reconnect duplicates sections of a deliverable. Metrics per state, especially input-required frequency per skill, reveal whether an Agent Card promises more autonomy than the agent delivers.

### Rules keyed to the state machine

- If human wait dominates $T_{\mathrm{task}}$, then invest in pre-delegation validation and better first messages before optimising agent speed.
- If a follow-up needs prior constraints, then reuse the contextId; if the subject or sensitivity changes, then start a new context without exception.
- If a task sits in input-required or auth-required past its expiry, then terminate it and release reservations rather than letting it linger.
- If downstream automation consumes results, then trigger on artefacts with validated schema and checksum, never on status messages.
- If rejection rates rise for a skill, then fix the card's stated scope or the client's targeting instead of retrying identical delegations.

### Sources
- [Agent2Agent protocol specification](https://a2a-protocol.org/dev/specification/)
- [Agent2Agent protocol specification 0.3.0](https://a2a-protocol.org/v0.3.0/specification/)

## Cheat sheet
- States: submitted, working, input/auth-required, completed/failed/canceled/rejected.
- Messages = conversation; artefacts = deliverables; contextId groups collaboration.
- Reuse context for follow-ups; new context bounds data sharing.
- Cancellation cooperative; terminal state reported truthfully.
- Validate artefacts; completed ≠ correct.

## Primary sources


- Agent2Agent Protocol Specification (latest released 1.0.0; Agent Card, operations, bindings, task states): https://a2a-protocol.org/dev/specification/
- Agent2Agent Protocol Specification 0.3.0 (legacy method/state names, for migration contrast): https://a2a-protocol.org/v0.3.0/specification/

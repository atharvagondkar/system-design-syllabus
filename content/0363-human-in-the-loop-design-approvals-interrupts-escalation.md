---
title: Human-in-the-loop design: approvals, interrupts, escalation
group: 17 · Latest AI systems design
order: 363
---
# Human-in-the-loop design: approvals, interrupts, escalation

> 17.3 Agent harness, context & memory engineering · Priority P1

## Definition

**Human-in-the-loop (HITL)** design decides where a person must approve, correct, or take over an agent's work: **approvals** before consequential actions, **interrupts** that pause a running agent for input or redirection, and **escalation** paths when the agent is stuck, uncertain, or out of its authority. Good HITL is a designed interface with explicit triggers, context packages for the human, timeouts, and resume mechanics — not a vague promise that "a human reviews things".

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| agent proposes     |     | human approval     |     | execute or revise  |
| action             | --> | gate               | --> |                    |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- escalation path ----+
```

## Intuition

Full autonomy and full manual control are both wrong defaults. The design variable is *which decisions* need a human, based on irreversibility, impact, and model confidence. Reversible, low-impact actions should flow without friction; irreversible or high-impact actions need approval; low-confidence situations need escalation. Every approval request taxes human attention, so the system must spend that attention where it buys the most risk reduction — an agent that asks permission for everything trains humans to approve everything, which is worse than asking rarely and meaningfully.

## How it works

**Approval gates.** Classify actions by reversibility × impact. Auto-allow reversible/low-impact (read, draft, sandbox edits). Approve-before-execute for irreversible/high-impact (send external email, payment, deploy, delete). The approval request must carry a decision-ready package: what action, exact arguments/diff, why the agent proposes it, expected effect, and undo options. Approving a vague summary is rubber-stamping; approving a concrete diff is review.

**Interrupts.** The human can pause a running agent, inject correction or new information, and resume; the agent can also interrupt itself to ask a clarifying question. Mechanically this needs durable state: checkpoint the run, release compute, resume on response with the human's input appended to context. Streaming UIs (AG-UI-style events) surface progress so interrupts are informed.

**Escalation.** Triggers: confidence below threshold, repeated tool failures, policy denial, budget exhaustion, out-of-scope request, user frustration signals. Escalation hands over with a summary package — goal, progress, attempts, current state, recommended next step — to a human or a more capable agent, with SLA expectations.

```
gate if: irreversible OR impact > threshold OR confidence < floor
approval package = action + exact args/diff + rationale + effect + undo path
timeout policy: expire -> cancel action (safe default) or proceed (only if pre-authorised class)
measure: approval rate, override rate, time-to-decide, incidents per 1k actions
```

**Feedback loop:** approval/override decisions are labelled data — they reveal where gates are misplaced and where the agent errs; review override patterns and adjust thresholds, prompts, or policy. **Timeouts:** an approval that never comes must resolve safely — cancel by default for irreversible actions, with reminders and delegation to a backup approver.

## Worked example

Hypothetical: a customer-support agent drafts replies and can issue refunds. Policy: replies auto-send for informational intents; refunds ≤ $25 auto-issue; refunds $25–$200 need agent-lead approval with the conversation, order, and rationale attached; above $200 escalate to a human specialist. Of 1,000 daily cases, suppose 700 auto-resolve, 220 need reply review, 60 need refund approval, 20 escalate. If review takes 40 seconds average, human time is roughly 3.1 hours/day versus reviewing everything at 11 hours. Override data shows leads reject 8% of refund proposals, mostly one intent category — a signal to fix that flow or lower its auto-limit. The numbers are hypothetical; the tiering by impact and the override feedback loop are the design.

## Comparisons & trade-offs

| HITL mode | Human role | Latency added | Best for | Risk |
|---|---|---|---|---|
| Approve-before-execute | Gatekeeper | Minutes–hours | Irreversible, high-impact actions | Approval fatigue, rubber-stamping |
| Review-after (audit) | Auditor | None upfront | Reversible actions, quality sampling | Harm done before review |
| Interrupt/steer | Collaborator | Interactive | Long creative/analytical runs | Human becomes bottleneck |
| Escalation on uncertainty | Rescuer | When triggered | Low-confidence, stuck, out-of-scope | Trigger thresholds mis-set |
| Full autonomy + monitoring | Supervisor of metrics | None | Proven, low-risk, high-volume | Silent drift without sampling |

## Failure modes & traps

- **Approval fatigue:** gating low-risk actions trains reflexive approval; reserve gates for irreversible/high-impact decisions.
- **Context-free approvals:** "Approve action?" without diff, rationale, or effect is not review; package the decision.
- **No timeout policy:** runs hang forever awaiting approval; expire safely, remind, delegate.
- **Escalation without handover package:** the human restarts from zero; summary, attempts, and state must travel.
- **Ignoring override data:** rejections are free labelled feedback; unreviewed, the same errors recur.
- **Confidence theatre:** gating on uncalibrated model self-confidence; validate thresholds against actual error rates.

## Interview follow-ups

**Q: Which actions get approval gates?** A: Irreversible or high-impact ones — sends, payments, deploys, deletions — classified by reversibility × impact, not by tool name alone.

**Q: How do you avoid rubber-stamping?** A: Few, meaningful gates; decision-ready packages with exact diffs; monitor approval/override rates and decision times.

**Q: What happens when approval times out?** A: Safe default — cancel the irreversible action, remind and delegate to a backup approver; never silently proceed.

**Q: How do interrupts work mechanically?** A: Durable checkpoint, compute released, human input appended on resume; progress streaming makes the interrupt informed.

**Q: How do HITL decisions improve the system?** A: Overrides are labelled data: they retune thresholds, reveal weak flows, and build eval sets.

## Deep dive — derivations, edge cases and decision rules

### Approvals are a queue, so size them like one

Human review capacity is a service rate, and agent fleets generate arrivals. With approval requests arriving at rate $\lambda$ per hour and each review taking mean time $1/\mu$, utilisation is $\rho = \lambda/\mu$; as $\rho$ approaches 1, waiting time explodes roughly like $1/(1-\rho)$ even before queueing subtleties. Little's law, $L = \lambda W$, then converts delay into stuck work: if 120 approvals arrive hourly and each waits $W=0.5$ hours, an average of 60 agent runs sit parked holding state, budget reservations, and user expectations. The economic gate criterion is equally explicit. Approve-before-execute is worth its friction when

$$
P(\text{error}) \times C_{\text{harm}} \;>\; C_{\text{review}} + C_{\text{delay}}
$$

where $C_{\text{delay}}$ includes the parked-run cost and the user's waiting. This inequality explains why the same action flips categories as volume grows: at low volume $C_{\text{delay}}$ is trivial and gating is cheap insurance; at high volume the queue term dominates and the correct response is sampling, better automation, or narrower gates — not more reviewers staring faster. Escalation triggers obey a similar accounting: a confidence threshold $\tau$ trades missed escalations against rescue load, and only a calibration curve of actual error versus stated confidence can place $\tau$ sensibly.

### A second example: production change agent

Hypothetical: an infrastructure agent proposes configuration changes; low-risk changes auto-apply, anything touching production traffic shaping needs an engineer's approval. The fleet proposes 300 changes a day, 18% gated, so 54 approvals daily at a median 6 minutes each — 5.4 reviewer-hours, split across three engineers, $\rho$ comfortable. Sensitivity: a noisy new detector doubles proposals to 600 and the gated share rises to 30% because the detector flags traffic-adjacent resources; arrivals become 180 approvals, 18 reviewer-hours, and the queue saturates. Median wait stretches from 20 minutes to over 4 hours, agents time out and re-propose, adding duplicate arrivals — a retry-driven feedback loop. The fix that restores stability is not exhortation but gate redesign: auto-apply changes whose blast radius is one canary cell with automatic rollback, reserving humans for multi-cell changes, which cuts gated share back under 10% while keeping expected harm roughly flat because rollback caps $C_{\text{harm}}$.

### Edges: fatigue, staleness, and split-brain resume

Approval fatigue shows up measurably as decision time collapsing toward two seconds and override rates near zero; at that point the gate is theatre with latency. Approvals also go stale: an action approved against state $S$ may execute against state $S'$ after a long wait, so the package needs a validity window and revalidation of preconditions at execution. Interrupts create split-brain risk when the human edits the underlying artefact directly while the agent's checkpoint still holds the old version; resume must reconcile or explicitly overwrite with consent. Escalation without a handover package burns the rescuer's first minutes reconstructing context, and escalation to a queue nobody staffs at night converts a stuck agent into a silently dead one. Finally, sticky always-approve decisions, convenient in SDKs, quietly widen authority beyond the single action the human thought they were blessing.

### Decision rules

- If forecast $\rho > 0.7$ for the reviewer pool at peak arrivals, then narrow gates, add sampling, or staff up before launch; queues do not forgive optimism.
- If $P(\text{error}) \times C_{\text{harm}}$ is below review-plus-delay cost for a class, then auto-allow it with audit sampling instead of gating.
- If median decision time falls under 10 seconds on complex packages, then treat the gate as failed and redesign the package or the gate.
- If approval wait can exceed the state-validity window, then revalidate preconditions at execution and expire stale approvals to cancel.
- If an interrupt lets humans edit shared artefacts, then version-check on resume and surface conflicts rather than overwriting silently.

### Sources

- [OpenAI Agents SDK human-in-the-loop](https://openai.github.io/openai-agents-python/beta/human_in_the_loop/)
- [LangChain human-in-the-loop middleware](https://docs.langchain.com/oss/python/langchain/human-in-the-loop)

## Cheat sheet

- Gate by irreversibility × impact; spend human attention where it buys risk reduction.
- Approval package: action, exact args/diff, rationale, effect, undo.
- Interrupts need durable checkpoint + resume; escalation needs handover package.
- Timeout resolves safely: cancel irreversible actions by default.
- Measure approval/override rates; feed overrides back into design.
- Calibrate confidence triggers against real error rates.

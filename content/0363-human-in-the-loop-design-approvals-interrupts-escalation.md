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

## Cheat sheet

- Gate by irreversibility × impact; spend human attention where it buys risk reduction.
- Approval package: action, exact args/diff, rationale, effect, undo.
- Interrupts need durable checkpoint + resume; escalation needs handover package.
- Timeout resolves safely: cancel irreversible actions by default.
- Measure approval/override rates; feed overrides back into design.
- Calibrate confidence triggers against real error rates.

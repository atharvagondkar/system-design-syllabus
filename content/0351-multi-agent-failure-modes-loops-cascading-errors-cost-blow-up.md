---
title: Multi-agent failure modes: loops, cascading errors, cost blow-up
group: 17 · Latest AI systems design
order: 351
---
# Multi-agent failure modes: loops, cascading errors, cost blow-up

> 17.2 Multi-agent systems design · Priority P0

## Definition

**Multi-agent failure modes** are the ways systems of interacting agents break beyond single-agent errors: **loops** (agents repeatedly triggering each other or repeating steps without progress), **cascading errors** (one agent's mistake poisoning others' inputs, amplifying through the system), and **cost blow-up** (token, tool, and time spend multiplying through parallelism, recursion, and retries). They share a root cause: agents are stochastic, verbose, and persuasive, so interactions create feedback paths that deterministic software does not have.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| agent loop         |     | tool/agent calls   |     | cost + error       |
|                    | --> |                    | --> | cascade            |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- circuit break / cap ----+
```

## Intuition

Single-agent failures are mostly local: a wrong answer, a failed tool call. Multi-agent failures are systemic — closer to distributed-systems failures (retry storms, cascading timeouts) crossed with social dynamics (groupthink, confident misinformation). An agent that hallucinates a fact does not just err; it writes that fact into shared state or a brief, where three other agents treat it as ground truth and build on it. The defences are therefore also systemic: budgets, circuit breakers, provenance, verification gates, and hard termination conditions enforced outside the models.

## How it works

**Loops.** Forms: an agent repeating the same tool call; two agents handing off back and forth; an orchestrator respawning workers for the same gap; debate rounds that never converge. Detection: step counters, repeated-state hashing (same tool + same arguments), no-progress metrics (new information per step trending to zero), and handoff cycle detection. Cure: hard caps on steps, rounds, handoffs, and total agents, plus a defined escalation when caps trip — caps without escalation just convert loops into silent truncation.

**Cascading errors.** Propagation paths: shared state (blackboard poisoning), briefs (orchestrator's wrong assumption replicated to all workers), and synthesis (one worker's hallucination laundered into the final answer with borrowed authority). Mitigations: provenance on every claim (who said it, based on what evidence), verification gates before results enter shared state, independence (workers that cannot see each other's drafts cannot copy errors), and contradiction checks at synthesis.

**Cost blow-up.** Multiplicative factors: parallelism (n workers each re-reading instructions), recursion depth, retries at every layer (retry amplification: 3 retries at each of 3 layers = up to 27 attempts at the leaf), and verbose inter-agent messages. The arithmetic to internalise:

```
retry amplification: attempts <= r1 x r2 x r3   (3 layers x 3 retries = 27)
run cost = sum over agents (input + output tokens) + tool costs
guardrails: per-run token ceiling, per-agent step cap, deadline, max agents
alert when: cost_per_successful_task rises, not just cost_per_run
```

Observability is the prerequisite for all of it: per-agent traces with inputs, outputs, tokens, latency, and parent linkage, so a failure can be attributed to a node in the tree rather than shrugged at.

## Worked example

Hypothetical post-mortem: a research system normally costs $0.40 per report. One query about an obscure company triggers a loop: the orchestrator judges coverage insufficient, spawns 5 more workers; their thin results again look insufficient; this repeats 6 rounds. Workers also retry a failing search API 3 times each. Spend for that single report reaches $11 — 27× normal — and the answer is still poor, because the information genuinely does not exist. Fixes that would have bounded it: a per-run ceiling of $1.50 enforced by the runtime; a gap-round cap of 2 with each round required to name new questions; deduplication of worker briefs (rounds 3–6 asked near-identical questions); and a "sufficient evidence or declare scarcity" exit, so absence of information is a valid terminal state rather than a trigger to search forever.

## Comparisons & trade-offs

| Failure | Early signal | Primary defence | Residual risk |
|---|---|---|---|
| Agent loop | Repeated tool calls, step count climbing | Step caps, state-hash detection, escalation | Premature cutoff on legitimately long tasks |
| Handoff ping-pong | A→B→A cycles | Handoff budget, cycle detection | Escalation queue overload |
| Cascading hallucination | Same unverified claim in many outputs | Provenance, verification gates, independence | Verifier shares blind spots |
| Cost blow-up | Tokens per run spiking vs baseline | Run ceiling, subtree budgets, retry limits | Degraded answers when ceiling trips |
| Retry storm | Tool error rate + call volume rising together | Circuit breakers, backoff with jitter, single retry layer | Slower recovery from transient faults |

## Failure modes & traps

- **Retries at every layer:** each layer's sensible retry multiplies the layer below; designate one retry owner per failure type.
- **Treating agent agreement as truth:** agents sharing a base model and inputs agree on errors; independence of sources matters more than headcount.
- **Caps that truncate silently:** a run cut at the budget returning a confident partial answer; flag incompleteness in the output.
- **No per-run ceiling because "average cost is fine":** averages hide the tail; one looping run can cost more than a hundred normal ones.
- **Shared state without provenance:** once a hallucination is on the blackboard, nobody can tell it from a verified fact.
- **Debugging from final answers only:** without trace trees, every incident review is guesswork.

## Interview follow-ups

**Q: How do you detect a loop versus a legitimately long task?** A: Progress metrics — new sources, new facts, state changes per step — plus repeated tool-call hashing. Long tasks make progress; loops revisit states.

**Q: Where do you put the cost ceiling?** A: In the runtime, per run and per subtree, counting actual tokens and tool spend, with graceful degradation and explicit incompleteness flags when it trips.

**Q: How do you stop one worker's error infecting synthesis?** A: Provenance and evidence requirements, verification before results are trusted, contradiction checks, and workers independent of each other's drafts.

**Q: Retry policy across layers?** A: One owner per failure class, bounded attempts, exponential backoff with jitter, circuit breakers on failing tools — never multiplicative retries.

**Q: What metrics page you?** A: Cost per successful task, loop/cap-trip rate, p95 run duration, and error rate by agent role — tail metrics, not averages.

## Cheat sheet

- Loops: step/round/handoff caps + progress detection + escalation path.
- Cascades: provenance, verification gates, worker independence.
- Cost: runtime-enforced per-run ceiling; watch tail, not average.
- Retry amplification multiplies across layers — one retry owner.
- "Information does not exist" must be a valid terminal state.
- Trace trees with per-agent tokens/latency are non-negotiable.

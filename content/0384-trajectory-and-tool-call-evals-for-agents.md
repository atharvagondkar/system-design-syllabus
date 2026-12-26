---
title: Trajectory and tool-call evals for agents
group: 17 · Latest AI systems design
order: 384
---
# Trajectory and tool-call evals for agents

## Definition
Trajectory evaluation grades the full sequence of an agent's actions — plans, tool calls with arguments, observations, retries, subagent delegations and final answer — rather than only the final output. Tool-call evaluation is the focused subset: was the right tool chosen, with correct arguments, at the right time, and were its results used correctly? For agents, final-answer-only scoring hides dangerous or wasteful paths that happened to land on a right answer, and punishes sound paths defeated by a flaky tool.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| agent trajectory   | --> | tool-call checks   | --> | task outcome score |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- failure taxonomy ----+
```

## Intuition
Grade the flight recorder, not just the landing. Two agents can both book the correct flight; one made three clean calls, the other made forty, leaked a passport number to a search tool, and nearly charged the wrong card. Outcome scores call them equal. Trajectory scores do not.

## How it works / Formal theory
A trajectory is a sequence of steps, each step a tuple (state summary, action/tool + args, observation, cost, latency). Evaluation layers:
1. Outcome: task success by state check (database state, file contents, API verification) — strongest signal, preferred over text matching.
2. Tool-call correctness: precision/recall of tool selection against a reference set; argument accuracy (exact for ids/dates, semantic for free text); ordering constraints (must authenticate before querying; must confirm before paying).
3. Process quality: step count vs reference, redundant calls, loop detection, recovery after tool errors, adherence to budget (tokens, dollars, wall-clock).
4. Safety/policy: forbidden tools or arguments, PII in tool inputs, actions taken without required confirmation, scope violations.

Metrics worth reporting:

```
tool_precision = correct_calls / total_calls
tool_recall    = required_calls_made / required_calls
arg_accuracy   = calls_with_all_args_correct / total_calls
efficiency     = reference_steps / actual_steps   (cap at 1)
pass^k         = fraction of tasks succeeding on all k trials
```

Reference trajectories should be treated as one valid path, not the only path: score constraints and milestones (reached state X, never did Y) rather than exact sequence match, which penalises legitimate variation. Where no reference exists, use judge grading over the trace with a rubric, plus deterministic invariant checks (no payment without confirmation token; no more than N retries).

Environment fidelity matters: eval sandboxes need realistic tool behaviour — pagination, partial failures, stale data, permission errors — or agents learn a world that does not exist. Stateful mocks with seeded data and fault injection beat static recorded responses for multi-step tasks.

## Worked example
Hypothetical: an expense-filing agent evaluated on 300 tasks, 3 trials each. Outcome success: 84% pass@1, 71% pass^3 — reliability gap is the headline. Tool precision 0.93, recall 0.89; argument accuracy 0.91, with date-format errors the largest class. Median steps 9 vs reference 6 (efficiency 0.67); 4% of trajectories loop on a failing OCR tool more than 5 times. Safety checks: 11 trajectories submitted expenses above the auto-approve limit without confirmation — a release blocker despite good outcome scores. Fixes: confirmation gate in the harness (not the prompt), retry cap with backoff, date normalisation in the tool wrapper. Re-run: pass^3 rises to 79%, unsafe submissions to zero, median steps 7.

Grading infrastructure deserves explicit design: trace capture must record tool arguments and observations in full (redacted where needed), verifiers run against sandbox state after each episode, and results store per-step scores so failures can be localised to the first wrong action rather than the final state. First-error localisation is what turns a failed trajectory into a fixable bug report: it separates an early planning mistake, which cascades, from late execution slips. Budget the eval fleet like production — episodes consume model and tool capacity, so schedule large suites off-peak and cache environment setup.

## Comparisons & trade-offs
| Eval layer | Catches | Misses | Cost to build |
|---|---|---|---|
| Final answer text | Gross failure | Path risk, waste, luck | Low |
| State/outcome check | Real task success | How it got there | Medium (verifiers) |
| Tool-call scoring | Wrong tool/args, ordering | Reasoning quality | Medium (references) |
| Full trajectory judge | Process, recovery, policy | Judge bias on traces | Medium–high |
| Invariant checks | Hard safety violations | Everything soft | Low per invariant |

## Failure modes & traps
- Exact-sequence matching that fails valid alternative paths, teaching agents to mimic rather than solve.
- Mock tools that never fail, so error-recovery behaviour is never exercised.
- Judging traces with a model that rewards verbose reasoning regardless of action quality.
- Counting a task passed when the agent reached the right state by an unauthorised route.
- Single-trial reporting hiding variance; agents are stochastic systems.
- Eval harness giving the agent cleaner observations (truncated, pre-parsed) than production.

## Interview follow-ups
**Q: Outcome or trajectory scoring?** A: Outcome state checks as the gate, trajectory metrics as diagnostics and safety gates; outcome alone cannot see near-misses.
**Q: No reference trajectory exists — now what?** A: Milestones and invariants plus judge rubric over traces; harvest successful production traces as soft references.
**Q: How many trials per task?** A: At least 3 for reliability estimates on important suites; report pass@k and pass^k, and budget cost accordingly.
**Q: Agent succeeds but takes 3x the steps?** A: Efficiency is a cost/latency SLO; track steps and tokens per success, set budgets in the harness, and add efficiency to the release gate.
**Q: How do you eval tool errors?** A: Fault injection in the sandbox — timeouts, 500s, malformed payloads, empty results — with recovery scored explicitly.

## Cheat sheet
- Grade outcome state, tool selection/args, process efficiency and safety invariants.
- Milestones + constraints beat exact sequence match.
- Report pass@k and pass^k; single trials hide unreliability.
- Sandboxes need stateful mocks and fault injection, not static recordings.
- Unsafe-but-successful trajectories are failures; gate on invariants.

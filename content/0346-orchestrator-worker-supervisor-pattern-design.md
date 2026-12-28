---
title: Orchestrator–worker / supervisor pattern design
group: 17 · Latest AI systems design
order: 346
---
# Orchestrator–worker / supervisor pattern design

> 17.2 Multi-agent systems design · Priority P0

## Definition

The **orchestrator–worker** (supervisor) pattern has one lead agent that decomposes a task, delegates subtasks to worker agents — often specialised by prompt, tools, or model — collects their results, and synthesises the final output. Workers do not talk to each other; all coordination flows through the orchestrator, which owns the plan, the budget, and accountability for the answer. It is the hub-and-spoke topology, as opposed to peer-to-peer swarms or a fixed pipeline.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| orchestrator       |     | worker agents      |     | shared result      |
|                    | --> | (scoped)           | --> | store              |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- supervisor checks ----+
```

## Intuition

Think of a tech lead with a team of contractors: the lead writes briefs, checks deliverables, and integrates. The pattern works because decomposition and synthesis are themselves the hard reasoning, and they stay in one context that sees the whole problem, while execution — searching, coding a module, analysing a dataset — is parallelised into fresh contexts that cannot pollute each other. Anthropic's multi-agent research system is the canonical public example: a lead agent plans, spawns search subagents in parallel, then synthesises, with a separate citation pass.

## How it works

A robust implementation has five moving parts. **(1) Decomposition:** the orchestrator turns the request into subtasks with explicit briefs — objective, output format, sources/tools to use, boundaries ("do not investigate X, another worker owns it"), and effort budget. Vague briefs are the top cause of duplicated or missing work. **(2) Worker contracts:** each worker returns a structured result (findings, evidence links, confidence, open questions), not free-form prose the orchestrator must re-parse. **(3) Scheduling:** independent subtasks run in parallel with a concurrency cap; dependent ones wait. **(4) Synthesis and gap-checking:** the orchestrator merges results, detects contradictions and uncovered areas, and may spawn a second round targeted at gaps. **(5) Budget enforcement:** global token, step, and time caps, subdivided per worker.

```
orchestrator: plan -> briefs[] (objective, format, tools, budget)
workers (parallel, capped): execute -> structured results
orchestrator: synthesise -> gap? spawn round 2 : final answer
total_cost = orchestrator_tokens + sum(worker_tokens)   # enforce <= run_budget
```

Model tiering is a major lever: a frontier model orchestrates (planning and synthesis are judgement-heavy), cheaper/faster models execute well-specified worker tasks. Workers should also have least-privilege tools — search workers read-only, only a designated worker writes. State lives with the orchestrator (or a shared store it controls); workers are stateless and disposable, which makes retries safe: re-run a failed worker with the same brief rather than resuming a corrupted session.

## Worked example

Hypothetical: "Compare five vendors for our data platform" — the orchestrator creates five vendor briefs plus one pricing brief, runs them six-wide in parallel. Each worker spends a hypothetical 25k tokens searching and reading; the orchestrator spends 30k planning and synthesising. Total ≈ 180k tokens. Sequential single-agent execution would spend fewer tokens (say 90k, no repeated instructions) but take roughly the sum of six research passes; at a hypothetical 40 seconds each, that is 4 minutes versus about 55 seconds wall-clock for the parallel version plus synthesis. If one worker returns thin evidence, the orchestrator's gap check spawns one follow-up brief (another 25k tokens) rather than redoing everything. The design decision to defend: paying 2× tokens for 4× latency improvement and per-vendor depth, because the product is an interactive report.

## Comparisons & trade-offs

| Pattern | Coordination | Strength | Weakness |
|---|---|---|---|
| Orchestrator–worker | Hub-and-spoke, lead owns plan | Parallelism + one accountable synthesis | Orchestrator bottleneck; brief quality critical |
| Swarm / handoffs | Peer routing, control passes | Flexible, conversational routing | No global plan; loops possible |
| Fixed pipeline | Predefined stages | Predictable, testable | Cannot adapt decomposition to task |
| Single agent + parallel tool calls | One loop | Simplest, coherent | Context fills; limited specialisation |
| Hierarchical supervisors | Tree of orchestrators | Scales to very large tasks | Budget/accountability diffuse |

## Failure modes & traps

- **Under-specified briefs:** workers duplicate each other or miss the actual question; include objective, format, boundaries, and effort in every brief.
- **Orchestrator context drowning:** if workers return raw dumps instead of distilled, structured results, synthesis quality collapses — cap result size.
- **Silent worker failure:** a timed-out worker treated as "no findings" biases the synthesis; surface failures explicitly and decide retry vs proceed.
- **Over-decomposition:** spawning workers for subtasks smaller than the brief overhead; set a minimum subtask size.
- **Unbounded rounds:** gap-checking loops forever; cap rounds and require each round to target named gaps.
- **Workers with write access by default:** parallel writers conflict; default read-only, single-writer for mutations.

## Interview follow-ups

**Q: How do you write a good worker brief?** A: Objective in one sentence, exact output schema, tools/sources allowed, explicit non-goals to prevent overlap, effort/token budget, and what "done" looks like.

**Q: What if two workers contradict each other?** A: The orchestrator compares evidence quality and recency, may spawn a targeted verification brief, and reports residual uncertainty rather than averaging claims.

**Q: How do you choose worker count?** A: By independence and budget: one worker per genuinely independent slice, concurrency capped by provider limits and cost; more workers than slices buys duplication.

**Q: Which model where?** A: Strongest model for orchestration/synthesis; cheaper models for well-specified execution; escalate a worker only when its brief proves hard.

**Q: How is this different from a swarm?** A: Control never leaves the orchestrator; workers cannot route to each other. That gives a global plan and budget at the price of a central bottleneck.

## Deep dive — derivations, edge cases and decision rules

### Where the parallelism actually saturates

Let a job split into $n$ worker slices, with serial orchestrator time $T_s$ (planning plus synthesis), mean worker time $T_w$, and concurrency cap $c$. Ignoring stragglers, makespan is approximately

$$T(n,c) \approx T_s + \left\lceil \frac{n}{c} \right\rceil T_w + T_{\text{gap}}$$

where $T_{\text{gap}}$ is any second round. The synthesis side imposes a harder ceiling than scheduling: if each worker returns $r$ tokens and the orchestrator can devote $S$ tokens to results after reserving space for its own reasoning and output, then $n \le S/r$. With $S = 60{,}000$ and $r = 4{,}000$, at most 15 reports fit. Raising $n$ therefore forces smaller $r$, trading depth per slice for breadth. Cost has the opposite shape: every worker repays a fixed brief-and-instructions overhead $h$, so total tokens grow as $n(h + w)$ for useful work $w$ per worker. The useful fraction $w/(h+w)$ is why slicing a 6k-token subtask behind a 3k-token brief is wasteful: a third of spend is repeated framing.

Stragglers bend the curve further. If worker durations are independent with a 10% chance each of exceeding twice the median, the probability that at least one of $n$ workers is such a straggler is $1 - 0.9^n$: 41% at $n=5$, 65% at $n=10$, 88% at $n=20$. Parallel makespan is set by the maximum, not the mean, so wide fan-outs need per-worker deadlines and a policy for synthesising from $n-1$ results rather than waiting indefinitely for the last report.

### Second example: auditing a monorepo migration

Hypothetical: an orchestrator audits 12 services for a database-driver migration, one worker per service. Each worker uses 18k tokens and about 50 seconds; planning plus synthesis takes 35k tokens and 40 seconds. At concurrency $c=6$, workers run in two waves, giving roughly $40 + 2 \times 50 = 140$ seconds and $35 + 12 \times 18 = 251$k tokens. A single agent doing the same reading sequentially might use 150k tokens (no repeated briefs) but take about 10 minutes and risk losing early services from context.

Sensitivity: drop concurrency to $c=3$ because of a provider limit and makespan rises to $40 + 4 \times 50 = 240$ seconds, while token cost is unchanged — concurrency buys latency, not efficiency. Alternatively keep $c=6$ but split each service in two ($n=24$, each worker 11k tokens because briefs repeat): tokens climb to $35 + 24 \times 11 = 299$k, four waves make latency worse at 240 seconds, and synthesis must reconcile 24 partial reports. Finer slicing only pays if it unlocks otherwise-idle concurrency or isolates a genuinely hard service.

### Edge cases worth designing for

- **Correlated slices:** if services share a library, twelve workers may each report the same root cause as twelve findings; deduplication keys (file path, symbol) must be part of the result schema.
- **One slice dominates:** a service ten times larger than the rest sets makespan alone; split by measured size, not by organisational unit.
- **Synthesis contradiction:** workers using different driver versions as reference produce incompatible recommendations; pin versions in every brief.
- **Partial completion presented as coverage:** a worker that timed out on tests must return an explicit unknown, and synthesis must list unaudited services by name.
- **Write conflicts during fixes:** read-only audit workers are safe in parallel, but remediation workers editing shared files need serialisation or disjoint file ownership.

### Decision rules

- If $n \times r$ would exceed the synthesis budget $S$, then shrink report size or add a summarisation layer; do not let truncation choose what survives.
- If useful work per worker $w < 2h$, then merge slices until framing overhead falls below roughly a third of worker spend.
- If p95 worker time exceeds $2\times$ the median, then set worker deadlines near p90 and synthesise with flagged gaps instead of blocking on the tail.
- If slices share mutable state or a common dependency, then assign one owner for the shared part and make other workers read-only consumers of its report.
- If a second gap round is proposed, then require it to name uncovered questions whose expected value exceeds another $n(h+w)$ spend; otherwise ship with stated uncertainty.

### Sources

- [Anthropic — How we built our multi-agent research system](https://www.anthropic.com/engineering/multi-agent-research-system)
- [Anthropic — Building effective agents](https://www.anthropic.com/engineering/building-effective-agents)

## Cheat sheet

- Hub-and-spoke: orchestrator plans, briefs, budgets, synthesises; workers execute statelessly.
- Brief = objective + output format + tools + boundaries + budget.
- Structured, size-capped worker results; never raw dumps.
- Frontier model orchestrates, cheaper models execute; read-only workers by default.
- Gap-check round, capped; retry failed workers from the same brief.
- Cost = orchestrator + Σ workers; enforce a run-level ceiling.

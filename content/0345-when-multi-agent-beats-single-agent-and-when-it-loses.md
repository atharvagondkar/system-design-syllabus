---
title: When multi-agent beats single-agent (and when it loses)
group: 17 · Latest AI systems design
order: 345
---
# When multi-agent beats single-agent (and when it loses)

> 17.2 Multi-agent systems design · Priority P0

## Definition

A **single-agent** system is one model loop with tools and a context window, however many steps it takes. A **multi-agent** system splits work across multiple model loops — separate contexts, often separate prompts, tools, or models — that coordinate by messages, handoffs, or shared state. The design question is not "how many agents sound impressive" but whether the task's structure rewards decomposition enough to pay the coordination tax: extra tokens, latency, failure modes, and the loss of a single coherent context.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| single agent       |     | decompose?         |     | multi-agent (if it |
| baseline           | --> | parallel?          | --> | pays)              |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- cost/latency/quality eval ----+
```

## Intuition

Two credible camps frame the debate. Anthropic's research system — an orchestrator spawning parallel subagents to search — reported large quality gains on breadth-first research, at roughly 15× the token cost of a single chat. Cognition's counter-argument ("don't build multi-agents") is that agents making interdependent decisions without shared context produce incoherent results: two subagents each make locally reasonable choices that conflict, like two engineers editing the same design without talking. Both are right, about different task shapes. Parallelisable, independent, read-heavy work rewards many agents; tightly coupled, write-heavy, sequential-decision work punishes them.

## How it works

Decide with four variables. **(1) Independence:** can subtasks proceed without seeing each other's intermediate decisions? Literature search, log analysis across services, and per-file code review can; designing one API cannot. **(2) Context pressure:** does the material exceed one window, or pollute it? Subagents act as context firewalls, returning distilled findings instead of raw dumps. **(3) Specialisation value:** do subtasks need different tools, permissions, models, or system prompts (a read-only researcher vs a write-capable executor)? **(4) Verifiability:** can each subtask's output be checked independently? If not, errors compound invisibly.

The costs are quantifiable. Coordination messages grow combinatorially if every agent talks to every other — n agents imply up to n(n−1)/2 pairwise channels, which is why real systems use a hub (orchestrator) instead. Token cost multiplies because each subagent re-reads instructions and re-derives context. Latency improves only for the parallel fraction: with parallel fraction p across k workers, speedup is bounded by Amdahl's law.

```
speedup <= 1 / ((1 - p) + p/k)        # p=0.8, k=5  ->  at most 2.78x, not 5x
value test: quality_gain x task_value  >  extra_tokens x price + coordination_risk
```

A useful default architecture is "single agent, but with subagents as tools": one accountable loop that may delegate bounded, read-heavy subtasks and synthesise results itself. That keeps one decision-maker while buying parallelism and context isolation where they pay.

## Worked example

Hypothetical: a due-diligence assistant must answer questions over 2,000 documents. Single agent: it searches sequentially, 12 searches × 8 seconds = ~96 seconds plus synthesis, and its context fills with raw excerpts. Multi-agent: an orchestrator spawns 6 search subagents in parallel, each covering a document slice and returning a 500-token brief; wall-clock drops to roughly 20 seconds of search plus 10 seconds of synthesis. Token cost, hypothetically, rises from 60k to 210k tokens (3.5×) because each subagent carries its own instructions and excerpts. If the product charges per report and users value the 3× speed, that trade wins. Contrast a coding task — "refactor the auth module" — split across 4 agents editing interdependent files: merge conflicts and inconsistent assumptions can make the result worse than one agent with full context, at higher cost. Same technology, opposite verdict, decided by task coupling.

## Comparisons & trade-offs

| Dimension | Single agent | Multi-agent |
|---|---|---|
| Context coherence | One shared, complete picture | Fragmented; decisions can conflict |
| Parallelism | Sequential tool calls (some parallel calls possible) | True parallel exploration |
| Token cost | Baseline | Commonly 3–15× for research-style systems |
| Latency | Sum of steps | Parallel fraction compresses; coordination adds overhead |
| Failure surface | One loop to debug | Loops, cascades, partial failures across agents |
| Permissions | One tool set | Per-agent least privilege (e.g. read-only scouts) |
| Best fit | Coupled, sequential, write-heavy tasks | Independent, breadth-first, read-heavy tasks |

## Failure modes & traps

- **Decomposing by org chart, not by task structure:** "researcher, writer, editor" agents for a task one loop does fine adds handoff loss at every boundary.
- **Subagents with overlapping write access:** concurrent edits to shared state produce conflicts no one owns.
- **Orchestrator as bottleneck and single point of confusion:** if the orchestrator's briefs are vague, five subagents faithfully execute five wrong interpretations.
- **No budget ceiling:** parallel agents multiply spend silently; cap total tokens, steps, and wall-clock per run.
- **Evaluating only the happy path:** multi-agent quality claims need evals on coupled tasks too, where the architecture can regress.
- **Debugging blindness:** without per-agent traces (inputs, outputs, cost), a bad final answer is unattributable.

## Interview follow-ups

**Q: When does multi-agent clearly win?** A: Breadth-first, independent, read-heavy work — research, monitoring many sources, reviewing many files — where parallelism and context isolation outweigh token cost, and outputs are independently checkable.

**Q: When does it clearly lose?** A: Tightly coupled sequential decisions, especially shared-state writing such as editing one codebase or negotiating one design; context fragmentation creates incoherence.

**Q: How do you get parallelism without full multi-agent complexity?** A: Parallel tool calls from one loop, or subagents-as-tools for bounded subtasks with distilled returns, keeping one accountable synthesist.

**Q: How would you prove multi-agent is better for a given product?** A: A/B on a fixed eval set measuring quality, latency, and cost per successful task — not per run — including coupled-task cases where it might regress.

**Q: What caps prevent cost blow-up?** A: Per-run token/dollar budget, max subagents, max depth, step limits per agent, and an orchestrator that stops spawning when marginal findings flatten.

## Deep dive — derivations, edge cases and decision rules

### Break-even needs a quality term, not just speed

Amdahl-style latency reasoning and token multiplication are necessary but insufficient, because the real question is whether decomposition buys correctness. Model a task as $n$ subtasks. A single agent succeeds with probability $P_1$. A multi-agent design succeeds when subtasks succeed and their outputs compose, so with per-subtask success $q$, composition success $g$, and verifier catch rate $v$ on subtask errors, a rough model is

$$
P_{\mathrm{multi}}\approx g\,\prod_{j=1}^{n}\bigl(q_j+(1-q_j)v_j\bigr)
$$

The composition term $g$ is where coupled tasks die: each subagent makes locally sensible choices, and the probability that $n$ independent choice sets are mutually consistent falls as coupling rises. Verifiers raise the product term but cannot repair inconsistent decisions they cannot see. Cost per successful task, the honest denominator, is run cost divided by success probability, so an architecture that is three times pricier and ten points more accurate may still lose. Context isolation is the genuine counterweight: when raw material exceeds one window, a single agent's $P_1$ collapses from truncation and distraction, while subagents returning distilled briefs keep the lead context clean. The decision is therefore empirical per task class, measured on evals that include coupled cases, not settled by architecture preference.

### Security-log triage versus contract drafting

Consider a hypothetical security operations task: triaging alerts across 14 cloud regions, each region's logs independent, findings checkable against known indicators. A single agent works sequentially for about 70 minutes and fills its context with raw log excerpts. Seven subagents each cover two regions in parallel and return structured findings; wall-clock falls to roughly 15 minutes including synthesis, token cost rises from 90,000 to about 260,000, and a verifier re-checks flagged indicators. Sensitivity: if alert volume doubles, subagent count can double with near-linear benefit because regions stay independent, whereas the single agent's context pressure worsens nonlinearly. Now vary coupling instead: drafting one contract with interdependent clauses split across four agents produces inconsistent definitions and cross-references, so $g$ drops, say, to 0.7, and even with strong subtask quality the product cannot beat one agent holding the whole document. If a lead agent instead drafts sequentially and subagents only review independently, writes stay single-threaded, $g$ recovers, and the extra agents contribute intelligence rather than competing actions. The same headcount, rearranged, flips the verdict.

### Failure modes that evals must catch

Orchestrators that decompose by org chart, researcher then writer then editor, pay handoff loss at every boundary for tasks one loop handles coherently. Subagents with overlapping write access create conflicts no participant owns, and merge effort quietly eats the parallelism gain. Vague briefs multiply error: five subagents execute five interpretations, and synthesis cannot recover the intended one. Uncapped spawning turns a hard task into a budget incident, so token, depth, subagent-count and wall-clock ceilings belong in the runtime, not in prompt pleading. Evaluation on breadth-first tasks alone manufactures false confidence; coupled-task suites are where regressions hide. Debugging without per-agent traces, inputs, outputs and cost, makes a bad final answer unattributable, which in production means the architecture cannot be improved systematically. Finally, token-matched baselines matter: some multi-agent gains shrink when the single agent is allowed the same total compute for self-consistency or longer reasoning.

### Decision thresholds

- If subtasks are independent, read-heavy and individually verifiable, then multi-agent parallelism is a strong candidate; pilot it against a token-matched single agent.
- If subtasks write shared state or make interdependent decisions, then keep one accountable writer and use other agents for review or retrieval only.
- If cost per successful task, not per run, is higher than the single-agent baseline on your eval set, then do not ship the decomposition.
- If raw material fits comfortably in one context with room to reason, then context isolation is not a justification; find another or stay single.
- If you cannot trace each subagent's inputs, outputs and spend, then cap the design at subagents-as-tools until observability exists.

### Sources
- [Anthropic, How we built our multi-agent research system](https://www.anthropic.com/engineering/multi-agent-research-system)
- [Cognition, Don't build multi-agents](https://cognition.ai/blog/dont-build-multi-agents)

## Cheat sheet

- Win: independent, parallel, read-heavy, verifiable subtasks; context firewalls.
- Lose: coupled decisions, shared writes, sequential reasoning.
- Anthropic research system: ~15× tokens for large quality gain on research tasks.
- Amdahl: speedup ≤ 1/((1−p) + p/k); coordination is the serial fraction.
- Default: one accountable agent, subagents as tools for bounded delegation.
- Judge on cost per successful task, with evals covering coupled cases.

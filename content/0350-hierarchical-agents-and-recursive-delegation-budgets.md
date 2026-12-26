---
title: Hierarchical agents and recursive delegation budgets
group: 17 · Latest AI systems design
order: 350
---
# Hierarchical agents and recursive delegation budgets

> 17.2 Multi-agent systems design · Priority P1

## Definition

**Hierarchical agents** organise delegation as a tree: a top-level agent delegates to mid-level supervisors, which delegate to leaf workers, and results flow back up. **Recursive delegation** is the mechanism — an agent that receives a task may itself spawn subagents for parts of it — and **delegation budgets** are the limits that keep recursion finite and affordable: maximum depth, maximum total agents, token/dollar ceilings per subtree, wall-clock deadlines, and step limits, all inherited and subdivided as work descends the tree.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| root agent +       |     | sub-orchestrators  |     | leaf workers       |
| budget             | --> |                    | --> |                    |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- budget roll-up ----+
```

## Intuition

Organisations discovered hierarchy because one manager cannot supervise fifty people; span of control saturates around five to ten reports. The same holds for an orchestrator whose context must hold every worker's brief and result. Hierarchy buys scale — each supervisor summarises its subtree, so the root sees digests, not raw output — at the price of telephone-game distortion: every summarisation layer can drop the detail that mattered, and accountability diffuses across layers. The engineering core is budget arithmetic: without hard, inherited limits, recursion is a fork bomb with an invoice.

## How it works

Each node receives a task plus a budget envelope. It may solve directly, or split the task and allocate sub-budgets to children whose sum, plus its own synthesis reserve, does not exceed its envelope. Budgets are enforced by the runtime, not by asking models nicely: the harness counts tokens, steps, and elapsed time per subtree and cuts off or escalates when a limit trips.

```
node_budget = own_reserve + sum(child_budgets) <= parent_allocation
depth <= D_max (commonly 2-3); total_agents <= N_max; deadline inherited, never extended
branching b, depth d  ->  worst-case agents = (b^(d+1) - 1)/(b - 1)
   b=4, d=3 -> 85 agents;  b=4, d=2 -> 21 agents
```

That exponential is the whole argument for caps: one extra depth level quadruples worst-case cost. Practical rules: depth 2 (root → supervisors → workers) covers most real systems; depth 3 needs explicit justification. Each level should add a distinct function — root decides strategy, supervisors own domains, workers execute — otherwise the layer is pure overhead and distortion. Results contracts matter more with depth: children return structured digests with evidence pointers, so a supervisor can spot-check rather than trust. Failure handling: a child that exhausts budget returns partial results plus a failure flag; the parent decides retry with more budget, reassign, or proceed degraded — but cannot exceed its own envelope without escalating to *its* parent.

Context design per node: the child gets a brief and relevant excerpts, not the parent's whole history. This context firewall is a benefit (focus, cost) and the main risk (the child cannot see the constraint that would change its approach), so briefs must carry global constraints explicitly: deadline, quality bar, forbidden actions, output format.

## Worked example

Hypothetical: a market-entry research task. Root agent (budget 400k tokens) splits into 4 regional supervisors, each allocated 85k tokens with 60k reserved at root for synthesis (4×85k + 60k = 400k). Each supervisor spawns up to 5 workers (competitors, pricing, regulation, channels, risks) at ~14k tokens each plus its own synthesis. Worst case agents: 1 + 4 + 20 = 25. If instead depth were uncapped and workers could spawn 5 each, worst case jumps to 125 agents and token spend could exceed 1.5M before anyone notices. With envelopes enforced by the runtime, the run *cannot* exceed 400k tokens; a supervisor that burns its allocation early returns partial coverage flagged as such, and the root's synthesis states which region is thin rather than hallucinating completeness.

## Comparisons & trade-offs

| Topology | Scales to | Synthesis quality | Cost control | Main risk |
|---|---|---|---|---|
| Flat orchestrator–worker | ~5–10 workers | Root sees all results directly | Simple, one budget | Root context saturation |
| Two-level hierarchy | Dozens of workers | One summarisation layer | Subtree envelopes | Digest distortion |
| Deep recursion (3+ levels) | Hundreds of agents | Multiple lossy layers | Needs strict runtime enforcement | Fork-bomb cost, diffuse accountability |
| Pipeline of specialists | Fixed stages | No synthesis, sequential refinement | Predictable | No adaptive decomposition |

## Failure modes & traps

- **Budget as prompt text:** telling a model "use at most 50k tokens" is a wish; enforcement belongs in the harness counting actual usage.
- **Depth without function:** a middle layer that merely forwards briefs and results adds latency, cost, and distortion for nothing.
- **Summarisation loss:** critical caveats die at each layer; require evidence links and confidence flags in digests, spot-check leaves.
- **Budget starvation asymmetry:** first child consumes the envelope, siblings get crumbs; allocate upfront, allow reallocation only from unspent reserves.
- **Deadline inversion:** children given deadlines after the parent's; inherit and subdivide time like tokens.
- **Invisible partial failure:** a subtree returns thin results presented as complete; partial-coverage flags must propagate to the root.

## Interview follow-ups

**Q: Why cap depth at 2–3?** A: Worst-case agent count grows as b^d; each layer also adds summarisation loss. Beyond 3 levels, cost and distortion outrun coordination benefit for nearly all tasks.

**Q: How are budgets enforced?** A: Runtime accounting per subtree — tokens, steps, time, agent count — with hard cutoffs and partial-result returns, not prompt instructions.

**Q: What does a supervisor add over flat orchestration?** A: Span-of-control relief: it holds domain context, briefs its workers, and returns a digest, so the root's context scales sublinearly with workers.

**Q: A child needs more budget mid-task — what happens?** A: It requests from its parent, which reallocates from reserve or siblings' unspent budget, or escalates upward; the root envelope is never silently exceeded.

**Q: How do you debug a bad root answer?** A: Trace tree: every node's brief, budget, digest, and evidence pointers, so you can find which layer distorted or dropped the key fact.

## Cheat sheet

- Hierarchy = span-of-control relief; price = summarisation distortion per layer.
- Worst-case agents ≈ (b^(d+1) − 1)/(b − 1); b=4, d=3 → 85.
- Budgets subdivided: own reserve + Σ children ≤ parent envelope; runtime-enforced.
- Depth 2 default, 3 with justification; each layer must add a function.
- Children get briefs + global constraints, not full parent history.
- Partial results flagged and propagated; never silently complete.

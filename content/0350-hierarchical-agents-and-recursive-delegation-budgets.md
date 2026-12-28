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

## Deep dive — derivations, edge cases and decision rules

### Allocating a fixed envelope across unequal children

Suppose a parent must divide budget $B$ among children whose quality grows with the logarithm of spend, $q_i = a_i \ln(1 + b_i)$, where $a_i$ reflects how much slice $i$ matters. Maximising total quality subject to $\sum b_i = B$ gives, by Lagrange multipliers, $a_i/(1+b_i) = \lambda$ for every funded child: marginal quality per token is equalised, so important slices get more, but with diminishing returns nobody gets everything. Equal splits are optimal only when slices are equally important and equally difficult, which is rarely measured and often false.

Depth taxes fidelity multiplicatively. If each summarisation layer preserves a given critical detail with probability $1-\varepsilon$, a leaf fact reaches the root intact with probability

$$P_{\text{root}} = (1-\varepsilon)^d$$

At $\varepsilon = 0.08$, depth 2 preserves 85% of such details and depth 4 only 72% — before any worker error. Evidence pointers that let the root verify a sample of leaf claims convert this from silent loss into detectable loss. Latency has the opposite geometry: critical-path time is the sum down one root-to-leaf chain, so depth adds serial synthesis delays even when total parallelism is enormous. A four-level tree with 20-second synthesis per level cannot answer in under about 80 seconds however wide it grows.

### Second example: security audit of a payments codebase

Hypothetical: a root agent audits authentication, payments, data export, and admin tooling. Total envelope 600k tokens, root reserves 90k for synthesis, leaving 510k. Weighting by risk and code size gives payments 210k, authentication 150k, export 90k, admin 60k. Each supervisor spawns at most 4 leaf workers, so worst case is $1 + 4 + 16 = 21$ agents. Leaf reports are capped at 3k tokens, so each supervisor reads at most 12k of leaf output and returns a 4k digest; the root reads 16k of digests, well inside its reserve.

Sensitivity: add a third delegation level so leaves can spawn file-level checkers, branching 4. Worst case jumps to $1 + 4 + 16 + 64 = 85$ agents, and if each leaf still spends its 12k allocation the envelope arithmetic breaks unless leaf budgets shrink to about 3k each — too small to read a payment module. Holding the envelope fixed, depth three forces shallower leaves; holding leaf depth fixed, cost roughly quadruples. If instead payments turns out clean after 90k tokens, its supervisor returns 120k unspent, which the root reallocates to export, where anomalies were found: reallocation from measured progress beats the initial weights.

### Edge cases in trees

- **Reserve erosion:** supervisors spend their synthesis reserve on more workers and return raw dumps upward; reserves must be fenced in the runtime, not merely labelled.
- **Deadline mismatch:** a child with a generous token budget but a deadline after the root's synthesis slot produces work nobody can use.
- **Asymmetric failure visibility:** three healthy subtrees and one silent one read as full coverage unless partial flags are mandatory fields in digests.
- **Recursive self-similarity:** a supervisor decomposes exactly as its parent did, adding a layer with no new function; require each level to state its distinct responsibility.
- **Budget laundering:** a child asks siblings directly for tokens, bypassing the parent's accounting; all transfers route through the parent ledger.

### Decision rules

- If a proposed level cannot name a function its parent lacks (domain context, tool access, verification), then flatten it.
- If $(1-\varepsilon)^d$ with your measured digest-loss rate falls below 0.8, then add evidence spot-checks or reduce depth.
- If one child consumes over 60% of its envelope in the first third of its deadline, then trigger a progress review rather than automatic top-up.
- If unspent budget returns from a finished subtree, then reallocate by marginal value across siblings, not proportionally to original shares.
- If worst-case agent count at chosen branching exceeds your trace-review capacity, then cap total agents explicitly; unauditable trees are liabilities.

### Sources

- [Anthropic engineering post on its multi-agent research system](https://www.anthropic.com/engineering/multi-agent-research-system)
- [Anthropic engineering post on building effective agents](https://www.anthropic.com/engineering/building-effective-agents)

## Cheat sheet

- Hierarchy = span-of-control relief; price = summarisation distortion per layer.
- Worst-case agents ≈ (b^(d+1) − 1)/(b − 1); b=4, d=3 → 85.
- Budgets subdivided: own reserve + Σ children ≤ parent envelope; runtime-enforced.
- Depth 2 default, 3 with justification; each layer must add a function.
- Children get briefs + global constraints, not full parent history.
- Partial results flagged and propagated; never silently complete.

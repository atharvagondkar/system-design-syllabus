---
title: Context engineering: budgeting, ordering, progressive disclosure
group: 17 · Latest AI systems design
order: 356
---
# Context engineering: budgeting, ordering, progressive disclosure

> 17.3 Agent harness, context & memory engineering · Priority P0

## Definition

**Context engineering** is the discipline of deciding what enters the model's context window on each call — instructions, conversation, tool results, retrieved documents, memory, examples — in what form, in what order, and within what token budget. It supersedes "prompt engineering" for agents because the prompt is no longer a static string a human wrote; it is a dynamically assembled artefact, rebuilt every turn from many sources, most of them machine-generated. The context window is the agent's entire working memory: anything not in it does not exist for the model, and anything in it competes for attention.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| system + task      |     | context            |     | model window       |
|                    | --> | budget/order       | --> |                    |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- progressive disclosure ----+
```

## Intuition

Two facts drive the field. First, attention is not uniform: models use the beginning and end of long contexts more reliably than the middle ("lost in the middle"), so ordering is a design variable, not an afterthought. Second, more context is not monotonically better: irrelevant material distracts, stale material misleads, and every token is re-read and re-billed on each subsequent call. The craft is curation under a budget — the smallest set of tokens that maximises the chance of the right next action.

## How it works

**Budgeting.** Allocate the window explicitly. For a hypothetical 200k-token window: system + instructions 4k, tool definitions 6k, conversation/task state 20k, retrieved material 30k, tool results (shaped) 40k, working scratchpad and recent turns the rest, with headroom reserved for output. When a section exceeds its allocation, something must shrink — summarise, truncate, or retrieve less — by policy, not by silent truncation of whatever happens to be oldest.

**Ordering.** Put stable instructions first (also enables prompt caching of the prefix), the task specification where it cannot be compacted away, retrieved evidence near the question it supports, and the most recent observations last, closest to generation. Repeat critical constraints near the end for long contexts.

**Progressive disclosure.** Do not load everything upfront: tool definitions, skill instructions, documentation, and file contents are loaded on demand when the model asks or when routing predicts need. A skills index of names+descriptions costs tens of tokens per skill; full instructions load only for the chosen skill. The same pattern applies to tools (search-then-load), memory (retrieve relevant entries), and codebases (file tree first, contents on request).

**Shaping.** Tool results are edited before entering context: truncate logs to head+tail, extract fields, summarise long documents with pointers to full text. Retrieved chunks carry source labels so the model can cite and the harness can audit.

```
budget: system 4k | tools 6k | task 20k | retrieval 30k | results 40k | recent rest | output reserve
assembly order: [cached prefix: system+tools] [task spec] [evidence] [history] [latest observation]
cost note: every token in context is re-billed each turn unless prefix-cached
```

**Compaction** closes the loop for long runs: when history approaches budget, summarise older turns into a structured digest (decisions, facts, open threads) and continue with digest + recent turns.

## Worked example

Hypothetical: a support agent with a 128k window. Naive assembly appends everything: after 25 turns with verbose tool results averaging 3k tokens, history alone is 75k, tool definitions 12k, and retrieval adds 20k — the model is reading 107k tokens per call, much of it stale, and answer quality degrades as the actual question sits buried mid-context. Engineered assembly: tool definitions loaded progressively (2k typical), tool results shaped to ~400 tokens each (10k total), conversation compacted to a 3k digest plus last 6 turns (8k), retrieval capped at 8k of labelled chunks. Per-call context falls to roughly 30k tokens — about 72% cheaper per call, faster, and with the task and latest evidence positioned where attention is strongest. Hypothetical numbers; the direction is consistently observed.

## Comparisons & trade-offs

| Strategy | Token cost | Quality effect | Risk |
|---|---|---|---|
| Append everything | Highest, grows unbounded | Degrades: distraction, lost-in-middle | Truncation of instructions |
| Budgeted sections | Controlled | Stable, predictable | Budget tuning per task type |
| Progressive disclosure | Low baseline | Focused context | Model must know to ask; routing errors |
| Retrieval into context | Moderate | Grounding in sources | Irrelevant chunks mislead |
| Compaction digests | Bounded for long runs | Preserves gist | Detail loss, summary errors |
| External memory + lookup | Low per call | Scales beyond window | Retrieval misses |

## Failure modes & traps

- **Silent truncation:** the window fills and the system prompt or task spec falls off; the agent drifts without any error surfacing.
- **Stale context:** superseded facts remain and outvote current ones; mark versions, remove or explicitly supersede.
- **Tool-result dumping:** raw logs and JSON blobs evict reasoning material; shape every result.
- **Instruction burial:** critical constraints placed once, early, in a 100k context; repeat near the decision point.
- **Retrieval without labels:** chunks the model cannot attribute produce uncitable, unauditable answers.
- **Optimising tokens only:** aggressive trimming that removes needed evidence trades quality for cost invisibly; measure both.

## Interview follow-ups

**Q: Prompt engineering versus context engineering?** A: Prompt engineering crafts a static instruction; context engineering manages a dynamic, budgeted assembly rebuilt each turn from history, tools, retrieval, and memory.

**Q: How do you allocate a context budget?** A: Explicit sections with caps — instructions, tools, task, evidence, results, recent turns, output reserve — and shrink policies per section when exceeded.

**Q: What is progressive disclosure here?** A: Loading tool definitions, skills, docs, and memory on demand from a cheap index, instead of paying full cost every turn.

**Q: Why does ordering matter?** A: Attention favours beginnings and ends; stable prefix also enables caching. Task and latest evidence go where they will be used.

**Q: How do you know context changes helped?** A: Eval task success, cost, and latency before/after on a fixed suite; context tweaks are hypotheses, not vibes.

## Deep dive — derivations, edge cases and decision rules

### Cache economics and the price of position

Context assembly interacts with prompt caching through prefix stability. If a cached prefix of $P$ tokens is billed at fraction $\alpha$ of the normal input price, and the variable suffix is $V$ tokens, per-call input cost is proportional to

$$C_{\text{call}} \propto \alpha P + V$$

so prefix stability is a direct cost lever. Moving stable material (instructions, tool definitions, reference tables) into the prefix and volatile material (timestamps, retrieved chunks, latest observation) after it can cut cost severalfold without removing a single token. The failure mode is a single volatile token early in the prefix — a session ID in the system prompt — invalidating cache for everything after it.

Progressive disclosure has an expected-value form. Loading a skill or tool definition of size $s$ upfront costs $s$ every call; loading on demand costs an index entry $i$ plus, with probability $p$ of being needed, a load round-trip costing $s$ plus extra latency. Disclosure wins when $i + p s < s$, i.e. $p < 1 - i/s$. For a 4k-token skill with a 60-token index entry, disclosure wins unless the skill is needed on more than about 98.5% of calls. Retrieval obeys a precision budget: if $k$ chunks of size $c$ are injected and only fraction $\pi$ are relevant, wasted tokens are $(1-\pi)kc$, and irrelevant chunks also compete for attention, so raising $k$ past the point where marginal precision collapses costs twice.

### Second example: contract question-answering for a legal team

Hypothetical: an agent answers questions over master service agreements. Naive assembly loads the full 90k-token contract plus 12k of instructions and tool definitions on every call: 102k input tokens per question, with the operative clause often mid-context. Engineered assembly keeps a cached 10k prefix (instructions, tools, clause taxonomy), retrieves the 6 most relevant clauses at about 700 tokens each, and appends the question and any prior exchange capped at 3k. Per-call input is roughly $10\text{k} + 4.2\text{k} + 3\text{k} = 17.2$k tokens, and with cache discount $\alpha = 0.1$ on the prefix, billed-equivalent input is near 8.2k — about twelve times cheaper than naive, with clauses adjacent to the question.

Sensitivity: if retrieval precision falls from 0.8 to 0.4 on amendments-heavy contracts, relevant clauses may be missing entirely; raising $k$ from 6 to 12 restores recall but doubles retrieval tokens to 8.4k and pushes early clauses toward the attention-poor middle. A better lever is clause-aware chunking with amendment supersession labels, which raises precision without raising $k$. If questions become mostly about one known contract, $p$ for loading it whole approaches 1 and the disclosure inequality flips: pin the contract in the cached prefix and skip retrieval.

### Edge cases in assembly

- **Cache-busting identifiers:** request IDs or timestamps in the system prompt destroy prefix reuse across calls.
- **Superseded evidence:** an old pricing table and its replacement both retrieved; without version labels the model averages or picks arbitrarily.
- **Instruction dilution:** safety constraints stated once, 80k tokens before the decision point, lose to a vivid recent tool result; repeat constraints near generation.
- **Index without affordance:** progressive disclosure fails if index descriptions do not let the model recognise when to load; descriptions are routing logic, not documentation.
- **Budget starvation of output:** assembly fills the window and leaves no room for a long answer; reserve output tokens as a first-class section.

### Decision rules

- If a section is stable across calls and larger than about 2k tokens, then place it in the cached prefix and audit for volatile tokens inside it.
- If a skill or tool is needed on fewer than 90% of calls, then disclose it progressively from an index rather than loading it upfront.
- If retrieval precision at chosen $k$ falls below 0.5 on labelled queries, then fix chunking and ranking before increasing $k$.
- If per-call context exceeds roughly 60% of the window in steady state, then introduce compaction or disclosure; headroom is needed for spikes.
- If answer quality drops as context grows on evals, then treat tokens as a cost to justify individually, not as free insurance.

### Sources

- [Anthropic — Effective context engineering for AI agents](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents)
- [Liu et al. — Lost in the Middle (original paper)](https://arxiv.org/abs/2307.03172)

## Cheat sheet

- Context is curated per turn under explicit section budgets.
- Order: cached stable prefix, task spec, evidence, history, latest observation last.
- Progressive disclosure for tools, skills, docs, memory.
- Shape tool results; label retrieved chunks with sources.
- Compaction digests for long runs; pin task spec against loss.
- More context ≠ better: distraction, staleness, re-billing cost.

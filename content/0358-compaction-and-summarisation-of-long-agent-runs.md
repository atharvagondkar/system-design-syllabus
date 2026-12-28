---
title: Compaction and summarisation of long agent runs
group: 17 · Latest AI systems design
order: 358
---
# Compaction and summarisation of long agent runs

> 17.3 Agent harness, context & memory engineering · Priority P1

## Definition

**Compaction** is the process of shrinking a long agent run's history so it fits the context window while preserving what future steps need: summarising older turns into a digest, dropping or archiving raw tool outputs, and retaining verbatim the elements that must not be paraphrased — task specification, key decisions, identifiers, open questions. It is lossy compression of working memory, performed by the harness (often using a model) at thresholds, and its quality determines whether hour three of a run is as coherent as minute three.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| long history       |     | structured         |     | digest + verbatim  |
|                    | --> | compaction         | --> | pins               |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- archive raw history ----+
```

## Intuition

A human on a long project keeps a notebook: decisions, findings, dead ends, next steps — not a transcript of every conversation. Compaction is writing that notebook under time pressure. Done well, the agent continues seamlessly; done badly, it forgets constraints, repeats completed work, re-asks settled questions, or confidently acts on a summary that inverted a negation. The engineering stance: compaction is a state-management operation with a schema, not "ask the model to summarise the chat".

## How it works

**Triggers:** token threshold (e.g. history exceeds 60–70% of budget), turn count, or phase boundaries (subtask complete). Compacting at phase boundaries loses less than compacting mid-investigation. **What to keep verbatim:** system instructions, original task, acceptance criteria, current plan and step cursor, identifiers (IDs, file paths, URLs, numbers), unresolved errors, and the most recent turns. **What to summarise:** exploration history, tool outputs, discarded options with reasons. **Digest schema** beats free prose:

```
## Task / acceptance criteria (verbatim)
## Decisions made (with rationale)
## Facts established (with sources)
## Work completed / artefacts produced (paths, IDs)
## Dead ends (do not retry)
## Open questions / next steps
## Current state snapshot
```

**Mechanics:** the harness sends history-to-compact plus the schema to a model (often the same or a cheaper one), receives the digest, then rebuilds context as system + task + digest + recent turns. Raw history is archived externally so details can be retrieved if the digest proves insufficient — compaction should be reversible at the storage layer even though the window moves on. **Verification:** check the digest contains required identifiers and constraints (string checks, schema validation); a digest missing the budget cap or the "do not email the client" constraint is rejected and regenerated. Repeated compaction (compacting a digest) compounds loss, so keep a cumulative structured state updated incrementally rather than re-summarising summaries.

Cost arithmetic: compaction itself costs a model call over the history, but every subsequent turn re-reads the smaller context. With prefix caching, note that compaction invalidates the cached prefix — another reason to compact at thresholds, not constantly.

## Worked example

Hypothetical: a research agent runs 80 steps; history grows to 150k tokens against a 200k window, and per-turn cost is dominated by re-reading stale search results. At step 50 the harness compacts: 110k tokens of exploration become a 4k structured digest (decisions, facts with sources, dead ends, open questions), keeping the task, plan, and last 8 turns verbatim. Context drops to roughly 35k tokens. Remaining 30 steps each save ~75k input tokens of re-reading — about 2.25M tokens saved for one compaction call costing ~110k input tokens. Quality check: the digest is validated to contain the three client constraints and the 12 source URLs; one missing constraint triggers regeneration. Hypothetical numbers; the break-even is typically reached within a few turns.

## Comparisons & trade-offs

| Approach | Fidelity | Cost profile | Best for |
|---|---|---|---|
| No compaction, bigger window | Perfect until truncation | Re-reads everything every turn | Short runs |
| Sliding window (drop oldest) | Loses early context silently | Cheap | Chat where recency dominates |
| Free-prose summarisation | Variable, negation risk | One call per compaction | Low-stakes continuity |
| Structured digest + verbatim pins | High for decisions/IDs | Compaction call + validation | Long agent runs |
| External memory + retrieval | Raw history preserved | Retrieval infrastructure | Runs needing exact recall later |
| Incremental state file | Cumulative, no re-summary loss | Harness complexity | Very long, multi-session work |

## Failure modes & traps

- **Constraint evaporation:** "never contact the customer directly" summarised away; pin constraints verbatim outside the digest.
- **Negation inversion:** "X was ruled out" becomes "X" in the digest; dead-ends section with explicit do-not-retry framing.
- **Identifier corruption:** IDs, paths, and numbers paraphrased into wrong values; keep verbatim, validate by string match.
- **Compacting mid-thought:** summarising an unfinished investigation loses the thread; prefer phase boundaries.
- **Summary-of-summary decay:** each compaction loses more; maintain cumulative structured state instead.
- **No archive:** raw history deleted, so a bad digest is unrecoverable; archive externally, retrieve on demand.

## Interview follow-ups

**Q: When do you trigger compaction?** A: At a token threshold around 60–70% of budget or at phase boundaries, whichever first — before truncation forces it.

**Q: What must never be summarised?** A: Task spec, acceptance criteria, constraints, identifiers, current plan/cursor, unresolved errors — pinned verbatim.

**Q: How do you validate a digest?** A: Schema checks plus presence checks for required constraints and identifiers; regenerate on failure.

**Q: Compaction versus a bigger context window?** A: Bigger windows delay but do not remove re-reading cost and attention dilution; compaction plus archiving scales further.

**Q: How do you recover detail lost in compaction?** A: Raw history archived externally and retrievable; the digest carries pointers to artefacts and sources.

## Deep dive — derivations, edge cases and decision rules

### Break-even, retention decay, and digest sizing

Compaction pays for itself when the per-turn saving, multiplied by remaining turns, exceeds the compaction call. If history $H$ is compacted to digest $D$ and $m$ turns remain, saving is about $m(H-D)$ input tokens against a compaction cost near $H$ input plus $D$ output, so break-even is

$$m^{*} \approx \frac{H}{H-D}$$

For $H = 110$k and $D = 4$k, $m^{*} \approx 1.04$ turns — almost immediate. The real costs are elsewhere: cache invalidation (the compacted prefix must be re-cached), quality risk, and the turns spent re-fetching details the digest dropped. Retention compounds across repeated compactions: if each compaction preserves a given detail with probability $1-\varepsilon$, after $k$ compactions survival is $(1-\varepsilon)^k$. At $\varepsilon = 0.1$, five compactions leave 59% survival for unpinned details, which is why cumulative structured state — updated incrementally, never re-summarised — beats serial summarisation for very long runs. Digest size trades against recall roughly logarithmically: doubling $D$ from 2k to 4k typically recovers far more decision-relevant detail than doubling from 8k to 16k, so budgets should start near the knee and grow only on measured recall failures.

Trigger timing interacts with attention: compacting at 60% of budget leaves room for the digest plus a burst of tool results; compacting at 95% risks the summariser itself receiving a truncated history, silently losing the beginning — often where constraints live.

### Second example: migrating 300 customer accounts

Hypothetical: an agent migrates customer accounts between billing systems, about 6 steps per account, 1,800 steps total, with approval pauses. History grows by roughly 900 tokens per step. Without compaction it would exceed a 200k window around step 220. The harness instead maintains a cumulative state file — accounts done, exceptions, mapping decisions, open approvals — updated each step, and compacts conversational history into a 5k digest whenever it passes 70k tokens, roughly every 75 steps. Per-call context stays near 25k tokens. Over 1,800 steps, input totals about $1800 \times 25\text{k} = 45$M tokens; a naive append-only design, even with a hypothetical million-token window, would re-read an average of 400k tokens per call, about 720M total.

Sensitivity: if the digest omits exception reasons and the agent re-investigates 8% of migrated accounts, that is 24 accounts times 6 steps of repeated work, plus customer-visible duplicate notices — quality loss swamps token savings. If compaction triggers every 25 steps instead of 75, cache invalidation and summariser calls triple while context only falls from 25k to about 18k per call; total input drops modestly but each extra compaction is another $(1-\varepsilon)$ retention roll on unpinned detail. The optimum is the least frequent compaction that keeps context comfortably inside budget.

### Edge cases compaction creates

- **Negation and exception loss:** "accounts on plan X are excluded" survives as "plan X accounts" with the exclusion dropped; exceptions deserve a pinned section.
- **Identifier drift:** account IDs paraphrased or truncated in digests cause actions on wrong records; identifiers are copied verbatim and string-validated.
- **Stale digest authority:** the digest says a migration failed, a later retry succeeded, but both statements persist; state updates must supersede, not accumulate contradictions.
- **Approval amnesia:** pending approvals summarised away, so the run waits forever or proceeds without them; approvals live in structured state outside the digest.
- **Summariser prompt injection:** tool output containing instructions gets summarised into the digest as if it were a decision; compaction input is untrusted text and needs provenance separation.

### Decision rules

- If remaining turns exceed about $2H/(H-D)$, then compact; below that, finishing in the current context is usually cheaper and safer.
- If a detail class (constraints, IDs, exceptions, approvals) must survive, then pin it verbatim outside the summarised region and validate presence after each compaction.
- If compactions per run exceed about five, then switch to incremental structured state; serial summarisation decay dominates.
- If digest validation fails twice, then fall back to archived raw history plus a larger digest rather than accepting a defective summary.
- If context passes 85% of budget without triggering, then treat it as a harness bug; forced truncation must never be the compaction mechanism.

### Sources

- [Anthropic guide to effective context engineering](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents)
- [MemGPT paper by Packer et al.](https://arxiv.org/abs/2310.08560)

## Cheat sheet

- Structured digest schema, not free-prose summary.
- Pin verbatim: task, criteria, constraints, IDs, plan, recent turns.
- Trigger at 60–70% of budget or phase boundaries.
- Validate digest contains required items; archive raw history.
- Incremental state beats summary-of-summary.
- Break-even: compaction call vs per-turn re-reading savings.

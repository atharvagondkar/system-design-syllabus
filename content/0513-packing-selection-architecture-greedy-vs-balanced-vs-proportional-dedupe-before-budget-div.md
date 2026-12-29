---
title: 'Packing/selection architecture: greedy vs balanced vs proportional, dedupe-before-budget, diversity-constrained selection, reorder last'
group: 17 · Latest AI systems design
order: 513
---
# Packing/selection architecture: greedy vs balanced vs proportional, dedupe-before-budget, diversity-constrained selection, reorder last

> 17.4 The RAG family: types & when each wins

## Definition

Chunk selection under a token budget is set optimisation, not list truncation. Retrieve broadly (for example 20), then select narrowly (send 5) under token and latency budgets with a packing architecture: greedy full-chunk fill in rank order, balanced equal-share truncation, or proportional shrink, chosen by question type and corpus shape. Near-duplicates are deduped before budgeting so they cannot crowd out distinct ranks 4-5; diversity and coverage constraints prevent five chunks from one article answering a multi-part question; a relevance floor stops filler while protecting multi-part evidence. Compression is allowed only with fidelity evaluation — answer presence, exact values and citations preserved. Selection and budgeting happen in rank order, edge-reorder for lost-in-the-middle last. Metrics: budget utilisation, drop-by-rank, source diversity, compression fidelity, in-prompt recall.

> Evidence note: built from public LinkedIn posts paraphrased 2026-12-29; author claims are labelled unverified and are starting points, not authority. Worked examples use hypothetical numbers, labelled as such, unless a source is named.

## Intuition

Greedy fill trusts the ranking completely: best chunks whole, until the money runs out. Balanced truncation distrusts it: every selected chunk gets an equal share, so breadth survives but each chunk may lose its crucial paragraph. Proportional shrink splits the difference. None wins universally — a single-fact question wants greedy depth on rank 1, a comparison question wants balanced breadth across sources, a long-document synthesis wants proportional coverage. The architecture's job is to make that choice explicit per question type, enforce diversity so selection is a set rather than five copies of one voice, and sequence operations correctly: dedupe, select, budget, compress if evaluated, reorder last. Each wrong order has a signature failure that metrics can name.

## How it works / Formal framework

- **Dedupe before budgeting.** Near-duplicate and same-source overlap removed first; duplicates must never spend tokens distinct evidence needed.
- **Pick packing by question type.** Greedy for single-fact depth, balanced for multi-source comparison, proportional for synthesis; classify or configure per route, log which ran.
- **Diversity/coverage constraints.** Per-source caps, coverage of question sub-parts, business signals beyond similarity; selection optimises the set, not each chunk alone.
- **Relevance floor with multi-part care.** Floor stops weak filler under skip-packing, tuned so second-part evidence for compound questions is not floored out.
- **Compression only with fidelity eval.** Answer-presence, exact-value and citation preservation measured per technique; select/budget in rank order, edge-reorder survivors last.

The quantitative spine is:

$$\max_{S}\ \text{value}(S)\ \text{s.t.}\ \sum_{i\in S}T_i\le B_{\text{evidence}},\ \text{per-source caps},\ \text{diversity}(S)\ge D_{\min}$$

Value is submodular in practice: the fifth chunk from one article adds less than the first from another. Greedy by rank ignores that; diversity-constrained selection prices it in.

## Diagram

```text
Retrieve broadly (e.g. 20) + rerank
        |
        v
Dedupe near-duplicates
        |
        v
Select set: packing + diversity + floor
        |
        v
Compress if fidelity-evaluated; budget check
        |
        v
Edge-reorder survivors; manifest
```

## Worked example

Hypothetical worked example (illustrative numbers only). Evidence budget 3,000 tokens; reranked chunks: three near-duplicate chunks from one policy (900 tokens each, ranks 1-3), then distinct chunks at ranks 4-7 (700, 650, 600, 550). Naive greedy admits ranks 1-3 plus part of 4: 2,700 tokens of one voice, utilisation 90%, diversity one source, and the comparison the user asked for is unanswerable. Dedupe-first collapses ranks 1-3 to the best 900, then greedy admits 900+700+650+600=2,850 across four sources. Balanced equal-share across five selected chunks gives 600 each, truncating the policy chunk's exception paragraph — breadth without the crucial detail. Proportional shrink at 85% preserves structure better. The architecture routes comparison questions to dedupe plus greedy with per-source cap 1, single-fact questions to pure greedy, and reports utilisation, diversity and drop-by-rank per route so the choice stays evidence-based.

## Worked selection arithmetic

Hypothetical numbers, labelled as such. Suppose the evidence budget is 3,000 tokens and reranked rendered costs are 900, 880, 860 (near-duplicates), 700, 650, 600, 550. Greedy without dedupe admits 900+880+860=2,640 and then only the 550 chunk fits in the remaining 360 — no, it does not fit, so utilisation stalls at 88% with one source. Dedupe-first admits 900+700+650+600=2,850 (95% utilisation, four sources). Balanced five-way share gives 600 tokens each and truncates four of five chunks. The arithmetic shows why order matters: dedupe changes the feasible set before any packing rule runs, and utilisation reported without diversity would rank the worst prompt as acceptable. Log admitted ranks, source count and utilisation together in the manifest so this comparison is routine, not forensic.

## Comparisons & trade-offs

| Approach | Strength | Weakness | When it wins |
|---|---|---|---|
| Greedy full-chunk fill | Depth on best evidence, simple | Duplicates/one source can monopolise | Single-fact, homogeneous corpus |
| Balanced equal-share | Breadth guaranteed | Truncates crucial paragraphs evenly | Multi-source comparison, uniform chunks |
| Proportional shrink | Preserves relative structure | Still lossy; needs fidelity checks | Synthesis over long documents |
| Diversity-constrained set selection | Optimises coverage under budget | More policy and metrics to maintain | Production multi-part RAG |

Utilisation alone is a trap metric: a prompt 98% full of duplicates is worse than 85% full of diverse evidence. Report utilisation beside diversity, drop-by-rank and in-prompt recall.

## Failure modes & traps

- Optimising budget utilisation while diversity collapses to one source.
- Deduping after budgeting, or not at all, so near-duplicates crowd out ranks 4-5.
- Relevance floor tuned on single-fact questions silently deleting multi-part evidence.
- Compression shipped on token savings without answer-presence and exact-value fidelity eval.
- Reordering before selection, letting position rather than relevance decide survival.

## Interview follow-ups

**1. How do you measure diversity usefully?**
Distinct sources/documents in the admitted set, sub-question coverage, and marginal value of each admitted chunk; slice answer quality by diversity bucket in replay.

**2. When does balanced beat greedy?**
Comparison and multi-part questions where breadth across sources matters more than depth in one, especially with uniform chunk sizes.

**3. Compression fidelity protocol?**
Per technique: answer still present, exact numbers/dates/citations preserved, noise removed, on labelled probes; gate keep-rate by fidelity, not savings.

**4. Latency budget interaction?**
Selection and compression cost time; cache chunk counts and compressed variants, cap candidate pool, and include assembler latency in the route budget.

**5. How does this interact with reranking?**
Reranker scores relevance; selection optimises the set under budget and diversity. Feeding diversity into reranking is possible, but keep manifest attribution separate.

## Mastery check

- Compare greedy, balanced and proportional packing on one corpus and budget.
- Specify dedupe-before-budget and diversity constraints with metrics.
- Gate compression on fidelity evaluation.
- Sequence select/budget in rank order, reorder last.

## Sources

- Alex Matos, 2026-09-07, context assembly as a real architecture stage — https://www.linkedin.com/posts/alexandre-matos_i-have-spent-the-last-few-years-building-activity-7502788737714638848-S1qL (author claims unverified)
- Dr. Mahdi Habibi, 2026-12-15, Pulse: reorder-then-trim cutting rank 1 — https://www.linkedin.com/pulse/lost-middle-your-reorder-put-best-chunk-last-budget-cut-habibi-tvqoe (author claims unverified)
- Shyam Sundar D, 2026-12-28, seed post on context assembly after the last retrieval metric — https://lnkd.in/p/dKj3vxh8 (author claims unverified)
- Re-verify fast-changing vendor, library and pricing claims against primary documentation; treat reported numbers as author claims until replicated on your own corpus and model.

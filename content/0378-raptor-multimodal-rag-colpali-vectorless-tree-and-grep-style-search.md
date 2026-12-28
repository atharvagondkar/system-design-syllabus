---
title: RAPTOR, multimodal RAG/ColPali, vectorless tree and grep-style search
group: 17 · Latest AI systems design
order: 378
---
# RAPTOR, multimodal RAG/ColPali, vectorless tree and grep-style search

> 17.4 The RAG family: types & when each wins · Priority P2

## Definition

Retrieval beyond flat text chunks. **RAPTOR** recursively clusters chunks and summarises them into a tree: leaf chunks, cluster summaries, summaries of summaries — retrieval can match at any level, from specific detail to corpus theme. **Multimodal RAG** indexes images, tables, and page layouts alongside text; **ColPali** embeds document page images directly with a vision-language model using ColBERT-style late interaction, skipping OCR/parsing pipelines. **Vectorless / tree-based retrieval** (e.g. PageIndex-style) navigates a document's table-of-contents tree with LLM reasoning instead of embeddings. **Grep-style search** uses exact string/regex matching over corpora or codebases — the agent-era rediscovery that lexical search over files often beats embeddings for precise lookups.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| documents/pages    |     | tree / ColPali /   |     | selected evidence  |
|                    | --> | grep search        | --> |                    |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- generate ----+
```

## Intuition

Flat chunk retrieval assumes relevance lives in uniform text fragments. Real documents have hierarchy (sections, chapters), visual structure (tables, figures, layouts that OCR destroys), and exact identifiers (function names, error codes) that embeddings blur. Each technique here restores one lost dimension: RAPTOR restores hierarchy, ColPali restores layout, tree navigation restores document structure and reasoning, grep restores exactness. The mature system combines them behind a router rather than crowning one.

## How it works

**RAPTOR:** embed leaf chunks → cluster (e.g. Gaussian mixture, soft clustering allowing overlap) → LLM-summarise each cluster → embed summaries → repeat upward. Query retrieves across all levels (collapsed tree) or traverses top-down. Thematic questions match high-level summaries; detail questions match leaves. Costs: summarisation at ingestion, tree maintenance on updates.

**ColPali/multimodal:** pages rendered as images → vision encoder produces per-patch embeddings → late interaction scoring (sum over query tokens of max patch similarity, as in ColBERT) → top pages passed to a vision-language model for answering. No OCR, tables/figures preserved visually. Costs: per-patch vector storage (thousands of vectors per page before compression), VLM generation cost, weaker exact-text matching than BM25.

**Vectorless tree retrieval:** build a hierarchical index from document structure (headings, page ranges, node summaries); at query time an LLM reasons over the tree — which sections could contain the answer — drills down, and extracts relevant pages. Interpretable path, strong on long structured documents (financial filings, manuals), but LLM calls per navigation step add latency/cost.

**Grep-style:** exact/regex search with context lines, as coding agents use over repositories. Deterministic, instant, perfect for identifiers and known strings; useless for paraphrase. In agent loops, grep + file reading is a retrieval strategy that competes with embeddings whenever the corpus is files and queries contain exact terms.

```
RAPTOR: chunks -> cluster -> summarise -> cluster -> summarise (tree); retrieve any level
ColPali: page image -> patch embeddings -> late interaction -> VLM answers from page images
Tree: TOC hierarchy + node summaries -> LLM navigates -> extract pages
Grep: regex over files -> exact matches with context; agent reads around hits
```

## Worked example

Hypothetical: a financial-filings assistant over 2,000 annual reports. Questions split: exact figures in tables (multimodal/tree), thematic risk summaries (RAPTOR high-level nodes), specific clause lookups (grep/BM25), narrative QA (hybrid RAG). ColPali-style page retrieval finds the income-statement page visually intact where OCR had scrambled columns; tree navigation locates "Risk Factors" sections deterministically; RAPTOR summaries answer "main themes across reports" without sampling five chunks. Routing by question type sends each to its mechanism; a single flat vector index would have been mediocre at all four. Storage note, hypothetical: ColPali patch vectors for 2,000 reports × 200 pages × ~1,000 patches is 400M vectors before compression — pooling/quantisation is mandatory, and that cost decides where multimodal indexing is applied selectively.

## Comparisons & trade-offs

| Technique | Restores | Indexing cost | Query cost | Weakness |
|---|---|---|---|---|
| RAPTOR | Hierarchy/themes | Clustering + summarisation | Low | Tree maintenance on updates |
| ColPali multimodal | Layout, tables, figures | Patch embeddings, large storage | VLM generation | Exact-text matching, storage |
| Vectorless tree | Document structure, reasoning path | Tree + node summaries | LLM navigation steps | Latency, structured docs only |
| Grep-style | Exactness | None (files as-is) | Instant | No semantic matching |
| Flat hybrid RAG | General text relevance | Embeddings + BM25 | Low | Hierarchy/layout/exactness gaps |

## Failure modes & traps

- **Multimodal storage explosion:** per-patch vectors without pooling/quantisation bankrupt the index budget.
- **RAPTOR summary drift:** cluster summaries blur specifics; detail questions must still reach leaves.
- **Tree navigation latency:** LLM reasoning per level adds seconds; cache paths, limit depth.
- **Grep-only retrieval:** paraphrased questions find nothing; pair with semantic search.
- **OCR pipeline assumed necessary:** for layout-heavy documents, page-image retrieval may beat parse-then-chunk entirely.
- **One mechanism for all questions:** route by question type; each technique has a slice where it dominates.

## Interview follow-ups

**Q: What does RAPTOR add over flat RAG?** A: Hierarchical summaries so thematic questions match cluster-level nodes while detail questions match leaves.

**Q: Why ColPali instead of OCR + text RAG?** A: Layout, tables, and figures survive as page images; late interaction over patches retrieves pages without parsing losses — at storage cost.

**Q: When does grep beat embeddings?** A: Exact identifiers, code, error strings, known phrases — deterministic and instant; embeddings blur precisely these.

**Q: Vectorless tree retrieval trade-off?** A: Interpretable structure-guided navigation on long documents, paid in LLM navigation latency per query.

**Q: How do you combine these?** A: Router by question type over shared corpus, fusing evidence with citations to pages/chunks/files.

## Deep dive — derivations, edge cases and decision rules

### Tree size, patch storage and exact-match cost

RAPTOR's index size follows the branching process used to build it. With $N$ leaf chunks, average cluster size $b$, and depth $D$, summary nodes number approximately

$$
N_{\mathrm{summary}}\approx N\left(\frac{1}{b}+\frac{1}{b^2}+\cdots+\frac{1}{b^D}\right)
= N\frac{1-b^{-D}}{b-1}.
$$

For $N=2{,}000{,}000$ and $b=8$, three summary levels add about $285{,}000$ nodes, roughly $14\%$ more vectors, before considering summarisation calls. ColPali scales by pages and patches instead. If $P$ pages each produce $m$ patch vectors of dimension $d$ stored at $s$ bytes, raw storage is $Pmds$. Pooling patches by factor $a$ divides that term by $a$, but may blur small table cells. Grep has the opposite profile: scanning $B$ bytes costs $O(B)$ without an index, while an inverted or trigram index trades storage for sublinear candidate generation. These formulas explain why a hybrid router is an economic necessity: each mechanism's cost is driven by a different corpus variable.

### Equipment-manual corpus, sized three ways

Take a hypothetical manufacturer with 40,000 manuals averaging 120 pages: $4.8$ million pages. At $1{,}024$ patches per page, $128$ dimensions and one byte per dimension after quantisation, ColPali-style storage is $4.8\times10^6\times1{,}024\times128\approx629$ GB before index overhead. Pooling four patches into one lowers this to about $157$ GB; pooling sixteen reaches $39$ GB, but a wiring-diagram label occupying one patch may be averaged into its neighbours. Sensitivity to page count is linear, so adding scanned appendices that raise pages by $25\%$ raises every storage figure by $25\%$. A RAPTOR layer over, say, 18 million text chunks with $b=10$ adds roughly $2$ million summary nodes across levels, manageable beside patch storage, yet rebuilding summaries after a safety bulletin changes could touch every ancestor of edited leaves. Grep over extracted text might scan 90 GB; at an effective $3$ GB/s per core it needs 30 core-seconds unindexed, trivial for an offline audit but too slow as an interactive path across many concurrent users. The sensible allocation is selective: page-image indexing for diagram-heavy manuals, tree summaries for thematic troubleshooting, exact search for part numbers.

### Edge cases that break each mechanism

Cluster summaries can merge two machines with similar names and attribute a torque value to the wrong model; leaf citations must remain reachable. Soft clustering duplicates chunks across branches, so update deletion must chase every summary containing a withdrawn instruction. Page-image retrieval struggles when the answer requires aggregating numbers across twelve pages, because late interaction ranks pages, not arithmetic. Tree navigation fails when headings are marketing labels rather than topical structure, and grep fails on hyphenated identifiers split across lines or OCR substitutions. Multilingual manuals add another twist: exact search may work for codes while semantic summaries silently favour the majority language.

### Selection rules

- If queries contain part numbers, error codes or quoted strings in over $20\%$ of traffic, then exact search must be a first-class route, not a fallback.
- If pooled patch storage still exceeds the index budget by more than $2\times$, then restrict page-image indexing to layout-critical collections.
- If a thematic question needs evidence from more than five documents, then prefer summary nodes before leaf chunks.
- If document structure has reliable headings and depth at least three, then tree navigation is admissible; otherwise use hybrid retrieval.
- If a summary node cannot enumerate its leaf provenance, then exclude it from safety-critical answers.

Index maintenance deserves the same arithmetic. Rebuilding a summary tree after frequent edits can cost more than query savings, while re-embedding page images after a scanner change may shift patch distributions. Version each index artefact, compare retrieval on frozen questions, and keep rollback paths until the new representation proves itself on detail and thematic slices.

### Sources
- [RAPTOR: Recursive Abstractive Processing for Tree-Organized Retrieval](https://arxiv.org/abs/2401.18059)
- [ColPali: Efficient Document Retrieval with Vision Language Models](https://arxiv.org/abs/2407.01449)

## Cheat sheet

- RAPTOR: cluster-summarise tree; retrieve at any abstraction level.
- ColPali: page-image patch embeddings + late interaction; no OCR; storage-heavy.
- Tree retrieval: LLM navigates TOC hierarchy; interpretable, slower.
- Grep: exact match supremacy for identifiers/code; pair with semantic search.
- Route by question type; no single mechanism covers hierarchy, layout, and exactness.
- Budget multimodal storage with pooling/quantisation.

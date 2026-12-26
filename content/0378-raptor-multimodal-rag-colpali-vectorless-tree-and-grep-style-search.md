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

## Cheat sheet

- RAPTOR: cluster-summarise tree; retrieve at any abstraction level.
- ColPali: page-image patch embeddings + late interaction; no OCR; storage-heavy.
- Tree retrieval: LLM navigates TOC hierarchy; interpretable, slower.
- Grep: exact match supremacy for identifiers/code; pair with semantic search.
- Route by question type; no single mechanism covers hierarchy, layout, and exactness.
- Budget multimodal storage with pooling/quantisation.

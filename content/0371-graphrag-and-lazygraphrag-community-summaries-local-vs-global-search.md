---
title: GraphRAG and LazyGraphRAG: community summaries, local vs global search
group: 17 · Latest AI systems design
order: 371
---
# GraphRAG and LazyGraphRAG: community summaries, local vs global search

> 17.4 The RAG family: types & when each wins · Priority P1

## Definition

**GraphRAG** (Microsoft Research) builds a knowledge graph from a corpus — entities, relationships, and claims extracted by an LLM — detects communities of densely connected entities (Leiden algorithm), and pre-generates summaries for each community at multiple hierarchy levels. Queries are answered in two modes: **local search** explores the neighbourhood of specific entities for detail questions; **global search** map-reduces over community summaries to answer corpus-wide synthesis questions ("what are the main themes across all reports?"). **LazyGraphRAG** defers the expensive LLM work: it builds the graph structure cheaply with NLP extraction, and only summarises relevant subgraphs at query time, trading query latency for dramatically lower indexing cost.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| documents          |     | entities +         |     | local/global       |
|                    | --> | communities        | --> | search             |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- community summaries ----+
```

## Intuition

Vector RAG retrieves chunks that resemble the question; it cannot answer questions whose answer is spread across the whole corpus with no single chunk containing it — "summarise the main risks mentioned across 5,000 incident reports" retrieves 5 chunks and hallucinates representativeness. GraphRAG's bet: precompute the corpus's structure and community-level summaries so global questions become map-reduce over summaries, while local questions traverse entity relationships that chunk similarity misses ("how is supplier X connected to the outage?"). The cost is indexing: LLM extraction over every chunk is expensive, which is exactly what LazyGraphRAG attacks.

## How it works

**Indexing (GraphRAG):** chunk documents → LLM extracts entities, relationships, and claims per chunk → merge/dedupe entities → build graph → Leiden community detection at several resolutions → LLM summarises each community → embed summaries and entity descriptions for retrieval. Indexing cost scales with corpus size and LLM extraction per chunk; updates require re-extraction and potentially re-clustering.

**Local search:** identify entities mentioned in the query, gather their neighbourhood (relationships, claims, source chunks, community context), assemble into context, generate. Suits specific, entity-centric questions.

**Global search:** take community summaries at a chosen hierarchy level, map: generate partial answers from batches of summaries, reduce: synthesise partials into the final answer. Suits thematic, corpus-wide questions. Cost per global query is high — many summary batches through the model — so it is routed, not default.

**LazyGraphRAG:** extract graph structure with cheaper NLP (noun-phrase/concept extraction) without LLM summarisation at index time; at query time, retrieve relevant subgraph via graph traversal + vector search, then summarise only that subgraph with an LLM. Indexing cost drops by orders of magnitude in Microsoft's reporting; query cost rises but stays bounded, and quality reportedly approaches GraphRAG on local-style questions.

```
GraphRAG index: chunks -> LLM extract entities/relations -> Leiden communities -> summarise communities
local query: entities -> neighbourhood + claims + chunks -> answer
global query: community summaries -> map partial answers -> reduce -> answer
Lazy: cheap graph at index; LLM summarisation only over query-relevant subgraph
```

## Worked example

Hypothetical: 8,000 analyst reports, leadership asks both "what did reports say about supplier X's capacity?" (local) and "what are the dominant themes this year?" (global). Vector RAG answers the first adequately and the second by sampling whichever chunks match "themes" — unrepresentative. GraphRAG indexing, hypothetically: extraction over ~60,000 chunks is the dominant cost (tens of thousands of LLM calls), plus community summarisation; global queries then map-reduce over a few hundred community summaries per question — expensive per query, so reserved for leadership synthesis. LazyGraphRAG variant: index cheaply, answer supplier questions by traversing X's subgraph and summarising it at query time; global questions still need broad summarisation, so route those to a periodic batch process. The decision hinges on query mix and corpus churn: high churn punishes GraphRAG's indexing cost.

## Comparisons & trade-offs

| Approach | Global synthesis | Local detail | Indexing cost | Query cost |
|---|---|---|---|---|
| Vector RAG | Poor — chunk sampling | Good | Low (embeddings) | Low |
| GraphRAG local | N/A | Strong, relational | High (LLM extraction + summaries) | Moderate |
| GraphRAG global | Strong, map-reduce summaries | N/A | High | High per query |
| LazyGraphRAG | Moderate | Strong | Low (NLP extraction) | Moderate (query-time summary) |
| RAPTOR/tree summaries | Moderate–strong | Moderate | Moderate | Low–moderate |

## Failure modes & traps

- **Indexing cost blindness:** LLM extraction over a large, churning corpus can dwarf query savings; model update cost before committing.
- **Extraction errors become graph facts:** hallucinated entities/relations pollute communities and answers; dedupe and confidence filtering matter.
- **Global search for local questions:** map-reducing summaries to answer a specific fact wastes money and loses detail; route by query type.
- **Community summaries going stale:** corpus updates without re-clustering/summarising leave global answers describing last quarter.
- **No provenance:** community summaries must trace to source chunks or global answers are unauditable.
- **GraphRAG where vector RAG suffices:** entity-relational and global questions must be a real share of traffic to justify it.

## Interview follow-ups

**Q: What question class does GraphRAG exist for?** A: Corpus-wide synthesis and entity-relationship questions that chunk similarity cannot answer representatively.

**Q: Local versus global search?** A: Local traverses entity neighbourhoods for specific questions; global map-reduces community summaries for thematic questions, at high per-query cost.

**Q: What does LazyGraphRAG change?** A: Defers LLM summarisation to query time over the relevant subgraph; indexing becomes cheap NLP extraction, shifting cost to queries.

**Q: When does GraphRAG lose?** A: High-churn corpora, mostly factoid queries, tight indexing budgets — vector/hybrid RAG wins on cost.

**Q: How do you keep graph answers auditable?** A: Provenance from entities/claims/summaries back to source chunks, cited in answers.

## Deep dive — derivations, edge cases and decision rules

### Break-even between precomputed summaries and lazy work

GraphRAG front-loads cost; LazyGraphRAG pays per query. Let indexing cost be $I_G$ for full GraphRAG and $I_L$ for the lazy variant, with per-query costs $q_G$ and $q_L$ for a given query class, and let the corpus be reindexed $r$ times over the planning horizon while serving $Q$ queries. Total costs are

$$
C_G = r I_G + Q q_G, \qquad C_L = r I_L + Q q_L, \qquad Q^{*} = \frac{r (I_G - I_L)}{q_L - q_G}
$$

where $Q^{*}$ is the query volume at which precomputation breaks even, assuming $q_L > q_G$ for that class. Microsoft's reported figures — lazy indexing near vector-RAG cost and a small fraction of full GraphRAG's — make $I_G - I_L$ large, so $Q^{*}$ is high unless global queries are frequent and reindexing rare. Churn enters through $r$: a corpus refreshed weekly multiplies the indexing term 52 times a year, while a static archive pays it once. Global search cost itself scales with community count at the chosen hierarchy level: map-reduce over $C$ summaries in batches of $B$ needs about $C/B$ map calls plus reduction, so choosing a coarser level (fewer, larger communities) cuts query cost while coarsening thematic resolution — a resolution-versus-price dial with no free setting.

### A second example: pharmaceutical safety-signal review

Hypothetical: a pharmacovigilance team holds 25,000 adverse-event narratives and asks weekly global questions ("which organ systems dominate reports for drug class X this quarter?") plus daily local ones about specific products. Full GraphRAG indexing over roughly 200,000 chunks, at a hypothetical USD 0.01 extraction cost per chunk, is about USD 2,000 per rebuild; quarterly rebuilds cost USD 8,000 a year. Global queries map-reduce over 400 community summaries, perhaps USD 6 each; at 50 global queries a year that is USD 300 — indexing dominates utterly. Sensitivity: if narratives arrive daily and regulators require fresh summaries, $r$ jumps and full GraphRAG becomes untenable, while LazyGraphRAG's cheap noun-phrase graph plus query-time summarisation of relevant subgraphs fits the churn. Conversely, if the same archive is frozen for a litigation hold and global questions arrive 20 times a day, $Q$ grows until precomputed summaries win on both cost and latency. The decision flips on $r$ and $Q$, not on model quality.

### Graph-specific failure edges

Entity extraction errors compound structurally: a hallucinated relationship creates edges that pull unrelated communities together, and Leiden clustering then summarises the contamination as if it were a theme. Entity resolution failures split one drug into three nodes under variant names, fragmenting its community and understating its signal in global answers. Community summaries freeze a point-in-time interpretation; incremental document additions without re-clustering leave summaries describing a corpus that no longer exists, and answers rarely disclose the vintage. Local search can over-traverse: expanding two hops from a hub entity floods context with weakly related claims, crowding out the specific evidence asked for. Provenance is fragile because summaries paraphrase; tracing a global claim back to source narratives requires stored claim-level links, not just community membership. Lazy variants trade these for query-time risks: relevance-test budgets that are too small prune the subgraph before the connecting entity appears.

### Decision rules

- If $Q$ over the horizon is below break-even $Q^{*}$ for global queries, then prefer lazy or vector approaches over full precomputation.
- If corpus churn forces reindexing more often than roughly monthly, then require lazy indexing or incremental update paths before adopting GraphRAG.
- If global questions are under about 5% of traffic, then route them to a batch synthesis process rather than maintaining community summaries for all queries.
- If entity-resolution precision on sampled extractions is below roughly 90%, then fix extraction before trusting community-level answers.
- If answers must be auditable to source text, then require claim-level provenance links from summaries; community membership alone is insufficient.

### Sources

- [From local to global: a Graph RAG approach to query-focused summarization](https://arxiv.org/abs/2404.16130)
- [Microsoft Research: LazyGraphRAG](https://www.microsoft.com/en-us/research/blog/lazygraphrag-setting-a-new-standard-for-quality-and-cost/)

## Cheat sheet

- GraphRAG: LLM-extracted graph + Leiden communities + community summaries.
- Local = entity neighbourhood; global = map-reduce over summaries.
- LazyGraphRAG: cheap index, query-time subgraph summarisation.
- Indexing cost and churn decide viability; route global queries sparingly.
- Extraction quality and provenance gate answer trust.
- Justify with real global/relational query share.

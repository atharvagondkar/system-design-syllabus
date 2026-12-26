---
title: LightRAG, HippoRAG and graph-retrieval variants
group: 17 · Latest AI systems design
order: 372
---
# LightRAG, HippoRAG and graph-retrieval variants

> 17.4 The RAG family: types & when each wins · Priority P2

## Definition

Graph-retrieval variants that trade GraphRAG's heavy indexing for lighter structures. **LightRAG** builds a graph of entities and relationships with keyword-based dual-level retrieval: low-level (specific entities) and high-level (themes/concepts) queries traverse the graph, and incremental updates merge new documents without full reindexing. **HippoRAG** mimics hippocampal memory indexing: an LLM extracts triples into a knowledge graph, and retrieval runs **Personalized PageRank** seeded from query entities, spreading activation across the graph to find associated passages — designed for multi-hop questions. Related variants (GraphRAG derivatives, path-based and subgraph retrievers) share the theme: use graph structure to retrieve connected evidence that pure similarity misses.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| documents/graph    |     | LightRAG/HippoRAG  |     | ranked context     |
|                    | --> | retrieval          | --> |                    |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- generate ----+
```

## Intuition

Multi-hop questions fail in vector RAG because the second hop's evidence does not resemble the question — it resembles the first hop's answer. Graph traversal fixes this structurally: from entity A, follow edges to B, then to the passages about B. HippoRAG's PageRank formulation is elegant because association strength decays with graph distance, mirroring how memory cues activate related material. LightRAG's angle is operational: GraphRAG's community summarisation is expensive and update-hostile, so keep the graph, drop the heavy precomputation, and retrieve by traversing from extracted keywords.

## How it works

**LightRAG:** indexing extracts entities/relationships per chunk (LLM), builds graph nodes/edges with descriptions, embeds entity/relation descriptions. Query processing extracts low-level keywords (entities) and high-level keywords (themes); retrieval matches keywords to graph elements, expands to neighbouring nodes/edges and their source chunks, and assembles context. Updates: new documents' entities/edges merge into the graph incrementally — no community re-detection or summary regeneration. Modes (local/global/hybrid/naive) select retrieval breadth.

**HippoRAG:** offline, LLM-based open information extraction produces triples (subject, predicate, object) forming a schemaless KG; passages link to their entities. Online, query entities are extracted and matched to graph nodes; Personalized PageRank with restart probability (typically α≈0.5 in the original formulation's spirit) propagates scores from seed nodes; passages ranked by aggregated node scores. HippoRAG 2 adds passage nodes into the graph and deeper context integration. The PageRank step is cheap graph computation; the LLM cost is concentrated in indexing extraction.

```
HippoRAG: seeds = query entities; PPR: r = alpha * seed + (1-alpha) * P^T r
passage score = sum of PPR scores of its entities -> top-k passages
LightRAG: keywords (low=entities, high=themes) -> match graph -> expand neighbours -> chunks
both: LLM extraction at index time is the main cost; traversal at query time is cheap
```

**Shared requirements:** entity resolution/deduplication quality, extraction fidelity, and fallback to vector retrieval when the graph has no path — graph methods complement rather than replace hybrid retrieval in most production designs.

## Worked example

Hypothetical: biomedical literature QA. Question: "Which drug interacts with the protein targeted by compound X?" Vector RAG retrieves passages about compound X but not the interaction passages, which mention the protein and drug, not X. HippoRAG: seed nodes {compound X}; PageRank spreads to {targets → protein P} strongly, then to {drug D interacts with P}; passages about D–P rank highly despite zero lexical overlap with the question. In the original HippoRAG evaluations on multi-hop QA benchmarks, this approach reported substantial gains over strong RAG baselines, particularly on multi-hop sets. LightRAG in a hypothetical enterprise corpus: incremental graph updates as documents arrive daily, dual-level retrieval answering both "who owns project Y" (low-level) and "main risks across projects" (high-level) without GraphRAG's re-summarisation bill.

## Comparisons & trade-offs

| Approach | Retrieval mechanism | Indexing cost | Updates | Strength |
|---|---|---|---|---|
| GraphRAG | Community summaries + local traversal | Highest | Re-extract/re-cluster | Global synthesis |
| LightRAG | Keyword → graph expansion | Moderate (extraction) | Incremental merge | Operational simplicity, dual-level |
| HippoRAG | Personalized PageRank over KG | Moderate (triple extraction) | Re-extract affected docs | Multi-hop association |
| Vector/hybrid RAG | Similarity + lexical | Lowest | Re-embed changed chunks | Factoid QA, simplicity |
| Path-based graph RAG | Explicit reasoning paths | Moderate | Varies | Interpretable multi-hop |

## Failure modes & traps

- **Extraction quality ceiling:** missed or hallucinated triples/entities break traversal paths; graph recall bounds answer recall.
- **Entity resolution failures:** "IBM" vs "International Business Machines" as separate nodes fragment the graph.
- **PageRank drift:** activation spreads into popular hub entities and drowns specific paths; seed weighting and restart tuning matter.
- **Graph-only retrieval:** questions with no entity anchor retrieve nothing; keep vector/BM25 fallback and fusion.
- **Stale graph on churn:** incremental merge helps, but deleted/changed facts need edge invalidation.
- **Benchmark-to-production gap:** multi-hop benchmark gains may not match your query mix; measure hop distribution first.

## Interview follow-ups

**Q: Why does graph traversal help multi-hop QA?** A: Second-hop evidence resembles the first hop's answer, not the question; edges carry retrieval across that gap.

**Q: How does HippoRAG rank passages?** A: Personalized PageRank seeded at query entities spreads activation; passages score by their entities' activation.

**Q: LightRAG versus GraphRAG operationally?** A: LightRAG skips community summarisation, retrieves by keyword-driven graph expansion, and merges updates incrementally — cheaper to run and update.

**Q: What is the main cost in all graph variants?** A: LLM extraction at indexing, plus entity resolution quality control.

**Q: Graph or hybrid vector retrieval?** A: Usually both: fuse graph-retrieved evidence with BM25/dense results, with fallback when the graph has no path.

## Cheat sheet

- LightRAG: dual-level keywords → graph expansion; incremental updates; no community summaries.
- HippoRAG: triples KG + Personalized PageRank from query entities → passage ranking.
- Graph methods fix multi-hop evidence gaps; extraction quality is the ceiling.
- Entity resolution and hub drift are the quiet failure modes.
- Fuse with hybrid retrieval; never graph-only.
- Justify by measured multi-hop query share.

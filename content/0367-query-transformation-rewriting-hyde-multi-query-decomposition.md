---
title: Query transformation: rewriting, HyDE, multi-query, decomposition
group: 17 · Latest AI systems design
order: 367
---
# Query transformation: rewriting, HyDE, multi-query, decomposition

> 17.4 The RAG family: types & when each wins · Priority P1

## Definition

**Query transformation** rewrites a user's question into one or more retrieval-friendly forms before searching. **Rewriting** clarifies and expands the query (resolving pronouns from conversation, adding synonyms, spelling out abbreviations). **HyDE** (Hypothetical Document Embeddings) has the model draft a hypothetical answer passage, then embeds that passage for retrieval — searching with something that looks like a document rather than a question. **Multi-query** generates several phrasings and retrieves for each, fusing results. **Decomposition** splits a complex question into sub-questions, retrieves for each, and combines evidence — the entry point to multi-hop retrieval.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| raw query          |     | rewrite/HyDE/multi |     | retrieval per sub- |
|                    | --> | -query             | --> | query              |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- merge + dedupe ----+
```

## Intuition

Users ask questions; indexes contain documents. The vocabulary, length, and structure mismatch between a 10-word question and a 500-word passage is where naive retrieval loses recall. Transformation bridges the gap: make the query look more like the documents (HyDE), cover more phrasings (multi-query), or break one hard retrieval into several easy ones (decomposition). Every transformation costs a model call and adds a failure mode — a rewrite can drift from intent — so transformations earn their place per query class, measured on evals.

## How it works

**Rewriting:** an LLM (often small/fast) rewrites with conversation context: "what about the second one?" becomes a standalone query naming the entity. Also: expand abbreviations, add domain synonyms, strip conversational filler. Keep the original query in the retrieval set as insurance against drift.

**HyDE:** prompt the model to write a plausible answer passage (it may contain invented facts — that is acceptable, because only its embedding is used for search, never shown as evidence). Embed the passage, retrieve nearest real documents. Works because answer-shaped text sits closer to real passages in embedding space than question-shaped text. Risk: for obscure topics the hypothetical passage is confidently wrong in a direction that retrieves wrong documents.

**Multi-query:** generate 3–5 variants (different phrasings, perspectives, keyword-focused vs semantic), retrieve top-k for each, fuse with reciprocal rank fusion, dedupe. Recall rises; so does latency and result-set size before reranking.

**Decomposition:** split compound/comparison/multi-hop questions into sub-questions, each independently retrievable; optionally sequence them when later sub-questions depend on earlier answers (least-to-most). Evidence is then synthesised with per-sub-question citations.

```
rewrite:   q' = LLM(q, history); retrieve(q') + retrieve(q) fused
HyDE:      h = LLM("write a passage answering q"); retrieve(embed(h))
multi:     {q1..qn} -> retrieve each -> RRF fuse -> rerank
decompose: q -> {s1, s2, s3} -> retrieve each -> synthesise with citations
cost: +1 small-model call (rewrite/HyDE) to +n retrievals (multi/decompose)
```

Routing decides which transformation a query gets: simple factoid → none or rewrite; vague/conversational → rewrite; vocabulary-mismatch domains → HyDE; comparison/multi-hop → decomposition. A cheap classifier or heuristics (question length, conjunctions, conversation dependence) can route without a model call.

## Worked example

Hypothetical: a legal-research assistant. Query: "Can we terminate for convenience?" — conversational, missing context (which contract type, jurisdiction). Rewrite with session context produces "termination for convenience clause SaaS master services agreement governing law" and recall of the governing clause improves. A comparison query, "How do our EU and US data-retention obligations differ?", decomposes into two sub-queries, each retrieving its regime's policy; synthesis contrasts them with citations per side. Eval illustration, hypothetical: on 400 labelled questions, recall@10 goes 74% (raw) → 82% (rewrite) → 85% (rewrite + multi-query on vague slice) → 88% on the comparison slice with decomposition, at the cost of one small-model call (~300ms) on transformed queries. Routing applies transformations only where they pay.

## Comparisons & trade-offs

| Technique | Fixes | Added cost | Main risk |
|---|---|---|---|
| Rewriting | Conversational/vague queries, abbreviations | 1 small-model call | Intent drift |
| HyDE | Question–document vocabulary mismatch | 1 generation + embedding | Wrong hypothetical retrieves wrong docs |
| Multi-query | Phrasing sensitivity, recall | n retrievals + fusion | Result flooding, latency |
| Decomposition | Multi-hop, comparisons | n retrievals + synthesis | Bad splits, dependent sub-questions |
| No transformation | — | Zero | Baseline recall ceiling |

## Failure modes & traps

- **Transforming every query:** simple factoids gain nothing and pay latency; route by query class.
- **Discarding the original query:** if the rewrite drifts, nothing anchors retrieval; always fuse original results in.
- **HyDE passage treated as evidence:** the hypothetical answer is a search probe, never a citation source.
- **Decomposition without dependency handling:** sub-question 2 needs sub-question 1's answer; sequence dependent splits.
- **Multi-query flooding:** five variants × top-20 overwhelms reranking/context; fuse and cap before rerank.
- **No eval per transformation:** each technique must show recall lift on its target slice.

## Interview follow-ups

**Q: Why does HyDE work if the passage may be wrong?** A: Only its embedding is used; answer-shaped text matches document distribution better than question-shaped text, and retrieved real documents supply the facts.

**Q: Rewrite or multi-query?** A: Rewrite fixes context-dependence and vagueness; multi-query hedges phrasing sensitivity. Often rewrite first, then variants of the rewrite.

**Q: When is decomposition necessary?** A: Multi-hop and comparison questions where no single chunk contains the evidence; each sub-question retrieves its piece.

**Q: How do you route transformations?** A: Heuristics or a small classifier on query features — conversational dependence, conjunctions, length — validated against eval slices.

**Q: What is the latency cost?** A: One small-model call for rewrite/HyDE, parallel retrievals for multi/decompose; budget it against the quality lift per slice.

## Cheat sheet

- Rewrite: standalone, expanded query; keep original in fusion.
- HyDE: embed a hypothetical answer passage; probe only, never evidence.
- Multi-query: variants → retrieve each → RRF fuse.
- Decomposition: sub-questions for multi-hop/comparison; handle dependencies.
- Route by query class; transform only where eval shows lift.
- Measure recall@k per slice before/after each technique.

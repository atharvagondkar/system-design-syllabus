---
title: KAG: schema-constrained knowledge graph + logical-form reasoning
group: 17 · Latest AI systems design
order: 373
---
# KAG: schema-constrained knowledge graph + logical-form reasoning

> 17.4 The RAG family: types & when each wins · Priority P1

## Definition

**KAG** (Knowledge Augmented Generation, from Ant Group's OpenSPG work) integrates a **schema-constrained knowledge graph** with LLM generation: domain knowledge is modelled with explicit types, relations, and rules in a graph; questions are decomposed into **logical forms** — structured reasoning steps mixing graph queries, retrieval, and computation — which are executed against the graph and document store, with results assembled into the answer. Where GraphRAG extracts an open graph from text, KAG starts from a designed schema for a professional domain (medicine, law, finance, e-government) where correctness and auditability outweigh open-endedness.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| question           |     | schema + logical   |     | knowledge graph    |
|                    | --> | form               | --> | query              |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- reason + answer ----+
```

## Intuition

Professional domains have structure that free-text retrieval wastes: entities have types, relations have constraints, and questions decompose into verifiable steps ("find patients with condition X, filter by contraindication Y, check dosage rule Z"). A schema-constrained graph encodes that structure once, with domain experts, and logical-form reasoning makes each step inspectable — you can see which graph query returned what. The trade is upfront modelling cost: someone must design and maintain the schema and populate the graph, which only pays where the domain is stable and errors are expensive.

## How it works

**Knowledge construction:** define schema (entity types, relation types, properties, constraints, rules) in a framework such as OpenSPG; populate from structured sources and document extraction constrained to the schema — extraction that cannot fit the schema is rejected or flagged, unlike open extraction that accepts anything. Mutual indexing links graph elements to source text chunks, so graph facts retain provenance.

**Reasoning:** the question is decomposed into a logical form — a small program of operators: entity linking, graph traversal/query, text retrieval, filtering, aggregation, arithmetic. Steps execute in dependency order; intermediate results feed later steps; the LLM plans and verbalises, while the graph and retriever supply facts. This is the key division: reasoning structure is explicit and executable, not implicit in a single generation.

```
question -> decompose to logical form:
  e1 = link("compound X"); p = query(e1 -targets-> Protein)
  d = query(p <-interacts- Drug); filter(d, approved=true)
  evidence = retrieve_chunks(d, p)   # provenance
answer = generate(evidence + graph results, cite steps)
schema constraint: every extracted fact must type-check against the domain schema
```

**Generation:** answers assemble graph results plus retrieved text, with citations to both. Rule-based constraints (dosage limits, eligibility rules) can be enforced as graph rules rather than hoped for in generation. Evaluation targets professional QA benchmarks where KAG reported gains over naive RAG, particularly on multi-hop and reasoning-heavy questions.

## Worked example

Hypothetical: a clinical-guideline assistant. Question: "For a patient with renal impairment on drug A, what dose adjustments apply if drug B is added?" Naive RAG retrieves guideline chunks mentioning A, B, and renal dosing, and the model improvises the combination. KAG-style: schema has Drug, Condition, Interaction, DosageRule types; logical form links A and B, queries interaction edges, filters dosage rules by renal-impairment condition, retrieves the exact guideline passages indexed to those graph nodes, and generates with citations to rule and text. If no interaction edge exists, the system says so explicitly instead of hallucinating one — a property schema constraint buys. Hypothetical illustration; the auditability of steps is the selling point in regulated domains.

## Comparisons & trade-offs

| Approach | Knowledge structure | Reasoning | Setup cost | Auditability |
|---|---|---|---|---|
| Naive/hybrid RAG | Chunks + embeddings | Implicit in generation | Low | Citations only |
| GraphRAG | Open extracted graph + communities | Local/global retrieval | High indexing | Moderate |
| KAG | Schema-constrained KG + text index | Explicit logical forms | Highest (schema design) | High — inspectable steps |
| Text-to-SQL over warehouse | Relational schema | Executable queries | Schema exists already | High |
| Rule engine + LLM verbaliser | Hand-written rules | Deterministic | Rule authoring | Highest, narrow coverage |

## Failure modes & traps

- **Schema design bottleneck:** domain experts must model types/relations; a wrong schema encodes wrong assumptions durably.
- **Population gaps:** graph missing facts that text contains; mutual indexing and text fallback are essential, not optional.
- **Logical-form errors:** decomposition or entity linking mistakes execute flawlessly to a wrong answer; step-level validation and confidence checks.
- **Maintenance drift:** guidelines change; graph, rules, and text index must update together or answers mix vintages.
- **Overkill for open domains:** schema constraint pays in stable professional domains, not general web QA.
- **Extraction type-checking rejected silently:** facts dropped for schema mismatch may be the important new ones; review queues for rejects.

## Interview follow-ups

**Q: KAG versus GraphRAG?** A: KAG is schema-first with logical-form reasoning for professional domains; GraphRAG is extraction-first with community summaries for open corpora. Auditability versus generality.

**Q: What does schema constraint buy?** A: Type-checked facts, enforceable rules, explicit absence ("no interaction edge") instead of hallucinated presence.

**Q: What is a logical form here?** A: A decomposed, executable plan — graph queries, retrieval, filters, computation — whose steps can be inspected and cited.

**Q: When is KAG worth its setup cost?** A: Stable, high-stakes domains with structured knowledge and reasoning-heavy questions — medicine, law, finance, government services.

**Q: How do graph and text stay consistent?** A: Mutual indexing between graph nodes and source chunks; updates propagate to both, with provenance preserved.

## Cheat sheet

- KAG = schema-constrained KG + logical-form reasoning + text retrieval.
- Schema first, extraction type-checked; explicit absence beats hallucination.
- Logical form: executable steps — link, query, filter, retrieve, compute.
- Mutual indexing graph ↔ chunks for provenance.
- Pays in stable professional domains; overkill for open QA.
- Maintenance: graph, rules, and text update together.

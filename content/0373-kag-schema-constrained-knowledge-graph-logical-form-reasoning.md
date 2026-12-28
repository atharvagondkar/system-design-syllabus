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

## Deep dive — derivations, edge cases and decision rules

### Step errors compound; schema coverage caps recall

A logical form with $s$ executed steps, each correct with probability $p_i$, succeeds end-to-end with probability

$$
P_{\text{form}} = \prod_{i=1}^{s} p_i
$$

so five steps at 0.95 each give 0.77, and a single weak step — entity linking at 0.80 — caps the whole form at 0.80 however perfect the rest. This argues for spending effort on the weakest operator, usually linking and decomposition, and for step-level validation that can retry or abstain. Schema coverage imposes a second ceiling: if the graph encodes a fraction $\gamma$ of facts the questions need, then at best $\gamma$ of questions are fully answerable from the graph, and the remainder must fall back to text retrieval or explicit absence. Effective accuracy is therefore bounded by roughly $\gamma \times P_{\text{form}}$ for graph-only answering, which is why mutual indexing to source chunks is a correctness feature, not a convenience. Population cost scales with extraction volume times type-checking and review of rejects; if a fraction $\rho$ of extracted facts fail schema validation and each needs human review at cost $c_r$, review burden is $\rho N c_r$, so a schema that rejects 20% of facts from a million-fact corpus creates 200,000 review items — schema design is partly queue design.

### A second example: customs and tariff eligibility

Hypothetical: a trade-compliance assistant answers whether goods qualify for preferential tariff rates, using a schema with Product, OriginRule, Certificate, and Agreement types. Questions decompose into linking the product code, querying origin rules for the agreement, filtering by value-added threshold, and retrieving the governing legal text. On a labelled set, linking is 0.93 accurate, rule query 0.99, threshold filter 0.98, giving $P_{\text{form}} \approx 0.90$ before generation. Sensitivity: product-code linking is the weak step; adding a clarification turn when linking confidence is low raises linking to 0.98 on resolved cases and end-to-end success to about 0.95, at the cost of one extra user interaction on 12% of queries. Coverage sensitivity cuts deeper: a new trade agreement adds rules the schema cannot express — cumulation provisions spanning three countries — so $\gamma$ for those questions is effectively zero until the schema grows a CumulationRule type; text fallback answers meanwhile, with lower auditability explicitly flagged.

### Where schema constraint hurts

Over-constrained schemas reject novel-but-true facts, and if rejects are silently dropped, the graph becomes confidently incomplete — worse than an open graph that at least contains the fact. Schema evolution is a migration problem: adding a relation type is easy, splitting one into two requires re-extracting or transforming every existing edge. Logical forms can be syntactically valid and semantically wrong, executing flawlessly against the wrong entity. Rule encoding invites a false sense of completeness; eligibility rules with exceptions, transitional provisions, and case-law overrides resist clean graph encoding, and the unencoded residue is where errors concentrate. Maintenance drift between graph, rules, and text index produces answers mixing vintages — a current rule citing superseded text. Finally, expert modelling time is the scarcest input; schemas designed without the people who answer the questions encode elegant irrelevance.

### Decision rules

- If any logical-form step measures below about 0.90 accuracy, then add validation, clarification, or retry for that step before adding more steps.
- If schema coverage $\gamma$ on sampled questions is below roughly 0.8, then keep text fallback prominent and label graph-absent answers as such.
- If extraction reject rate $\rho$ exceeds about 5%, then review whether the schema or the extractor is wrong; do not silently drop rejects.
- If the domain's rules change faster than schema migrations can ship, then prefer open-graph or text approaches with lighter structure.
- If wrong answers carry regulatory cost, then require step-level citations and explicit-absence responses over fluent completion.

### Sources

- [KAG: boosting LLMs in professional domains via knowledge augmented generation](https://arxiv.org/abs/2409.13731)
- [OpenSPG knowledge graph engine](https://github.com/OpenSPG/openspg)

## Cheat sheet

- KAG = schema-constrained KG + logical-form reasoning + text retrieval.
- Schema first, extraction type-checked; explicit absence beats hallucination.
- Logical form: executable steps — link, query, filter, retrieve, compute.
- Mutual indexing graph ↔ chunks for provenance.
- Pays in stable professional domains; overkill for open QA.
- Maintenance: graph, rules, and text update together.

---
title: MAG and TAG: memory-augmented and tool/SQL/API-augmented generation
group: 17 · Latest AI systems design
order: 375
---
# MAG and TAG: memory-augmented and tool/SQL/API-augmented generation

> 17.4 The RAG family: types & when each wins · Priority P2

## Definition

**MAG** (Memory-Augmented Generation) and **TAG** (Tool-Augmented / Table-Augmented Generation in different literatures; here tool/SQL/API-augmented generation) name two directions beyond document RAG. MAG grounds generation in a persistent **memory** — episodic/semantic stores of prior interactions and facts — retrieved and injected at query time. TAG grounds generation in **structured computation**: the model writes SQL, calls APIs, or invokes tools to fetch exact values from databases and services, instead of retrieving text that mentions approximate values. Both recognise that many questions are not answered by passages: they are answered by remembering, or by computing.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| query              |     | memory / tool /    |     | evidence           |
|                    | --> | SQL (MAG/TAG)      | --> |                    |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- generate ----+
```

## Intuition

"How many orders did we ship last Tuesday, and how does that compare with what you told me last week?" needs a database query and a memory, not a document chunk. RAG over text would retrieve reports that mention shipping and improvise numbers. The taxonomy lesson: match the grounding source to the question type — documents for knowledge, memory for continuity, tools/SQL for exact structured facts, computation for arithmetic. Systems that force every question through text retrieval hallucinate precisely where exactness was available.

## How it works

**MAG mechanics:** memory write path extracts episodes/facts from interactions into stores with provenance and timestamps; read path retrieves relevant memories for the current query (similarity + recency + entity match) and injects them labelled as memory, distinct from retrieved documents. Update/conflict rules decide when new facts supersede old. The generation prompt distinguishes "remembered" from "retrieved" from "computed" so answers can attribute correctly.

**TAG mechanics:** schema-aware text-to-SQL (tables, columns, joins, example queries provided), SQL validation (read-only, row limits, tenant filters injected), execution in a sandbox with timeouts, result shaping back into context; or API tool calls with typed parameters. The model plans the query, the database computes the answer; the model verbalises with the exact result. Self-correction loop: execution errors returned for query repair, bounded attempts.

```
router: question type -> documents (RAG) | memory (MAG) | SQL/API (TAG) | computation | combination
TAG: schema + question -> SQL -> validate (read-only, ACL, LIMIT) -> execute -> verbalise exact result
MAG: query -> retrieve memories (relevance+recency, labelled, dated) -> generate with attribution
```

**Routing** is the system design core: a classifier or the model itself decides grounding sources per question, often combining them — memory for user context, SQL for numbers, documents for policy text. Guardrails differ per source: SQL needs injection/ACL safety, memory needs privacy/poisoning controls, documents need freshness/ACL filtering.

## Worked example

Hypothetical: an operations copilot. Question: "Are we above the error budget you flagged yesterday?" Routing decomposes: MAG retrieves yesterday's flagged budget and context (memory, dated); TAG queries the metrics warehouse for current error rate via validated SQL; RAG retrieves the error-budget policy definition. Answer: "Yesterday's flag was 0.8% against a 1.0% budget (memory, 12 May); current 24h rate is 1.13% (warehouse query, exact); policy defines breach as two consecutive days above budget (policy doc §3) — so today is day one above." Each clause attributes to its source type. A text-only RAG system would have retrieved an old report and guessed the current rate. Hypothetical, but this composition is the production pattern.

## Comparisons & trade-offs

| Grounding source | Answers | Exactness | Main risk |
|---|---|---|---|
| Document RAG | Knowledge, policy, procedures | As good as retrieval + faithfulness | Retrieval misses, stale chunks |
| MAG (memory) | Continuity, preferences, history | As good as memory hygiene | Poisoning, stale facts, privacy |
| TAG (SQL/API) | Counts, aggregates, current state | Exact from source systems | Query errors, ACL/injection safety |
| Computation tools | Arithmetic, transforms | Exact | Wrong formula/inputs |
| Parametric only | General knowledge | Unverifiable | Hallucination |

## Failure modes & traps

- **Text RAG for numeric questions:** retrieving passages that mention numbers instead of querying the system of record.
- **Unvalidated SQL:** write access, missing tenant filters, or unbounded scans; read-only roles, injected ACL predicates, LIMITs, timeouts.
- **Memory without dates/provenance:** stale remembered facts presented as current truth.
- **Routing everything to one source:** mixed questions need composition; single-source answers are partial or invented.
- **Attribution collapse:** blending memory, documents, and computed values without labels makes answers unauditable.
- **Schema-blind text-to-SQL:** without table/column semantics and examples, query accuracy collapses.

## Interview follow-ups

**Q: When is TAG the right grounding?** A: Exact, current, structured facts — counts, aggregates, statuses — where a database/API is the system of record.

**Q: How do you make text-to-SQL safe?** A: Read-only role, schema allowlist, injected tenant predicates, row/time limits, validation before execution, sandboxed run.

**Q: MAG versus conversation history?** A: History is raw recent turns; memory is extracted, dated, retrievable facts/episodes across sessions with update rules.

**Q: How does routing work?** A: Classify question type (knowledge, continuity, exact data, computation) and compose sources; label each in the prompt for attribution.

**Q: Biggest MAG risk?** A: Poisoned or stale memory persisting across sessions; provenance, trust levels, and supersession rules.

## Deep dive — derivations, edge cases and decision rules

### Routing accuracy bounds the whole composition

When a router sends each question to grounding sources, end-to-end correctness factorises as

$$
P_{\text{correct}} \approx \sum_{\text{classes}} w_j \, P(\text{route correctly} \mid j) \, P(\text{answer} \mid \text{correct source}, j)
$$

so a router that misroutes 15% of numeric questions to document RAG caps those questions at RAG's improvisation accuracy however good the SQL path is. TAG has its own compounding: text-to-SQL must pick the right tables, joins, filters, and aggregation; with per-element accuracy near 0.95 across five elements, exact-query success is about 0.77, which is why execution feedback and self-repair loops matter — a failed or empty result is a detectable signal, unlike a fluent wrong number. Scan cost is the capacity term: an unindexed aggregation over $R$ rows costs $O(R)$ per question, so TAG endpoints need the same query governance as analyst SQL — read-only replicas, timeouts, row limits, and preferably pre-aggregated semantic-layer metrics. MAG's governing quantity is memory precision: if retrieved memories are relevant and current with probability $\pi$, injecting $m$ memories adds signal roughly proportional to $\pi m$ and distraction proportional to $(1-\pi)m$, so indiscriminate memory stuffing eventually nets negative.

### A second example: retail inventory and customer preferences

Hypothetical: a retail copilot answers store managers. "How many units of SKU 4417 are in the Leeds store, and did we already promise any to the customer who emailed yesterday?" decomposes into TAG for live inventory, MAG for yesterday's promise, and possibly RAG for the returns policy. The SQL path returns an exact count from the inventory system in 300 ms; the memory path retrieves a dated note that 12 units were reserved. Sensitivity: if the router sends the inventory half to document RAG, it retrieves yesterday's stock report and answers a stale count with confidence — the single most damaging error class. If memory retrieval precision $\pi$ drops because the store's notes include many similar reservations, injecting the top five memories confuses which customer was promised what; restricting to entity-matched, dated memories with supersession (a later cancellation overriding the reservation) restores precision. Scan sensitivity appears at peak: manager questions hitting the transactional inventory table during trading hours contend with point-of-sale writes, so routing TAG reads to a replica with a stated freshness lag trades seconds of staleness for isolation.

### Composition hazards

Attribution collapse is the signature failure: an answer blending a remembered figure, a queried figure, and a document figure without labels cannot be audited, and users trust the blend as if uniformly exact. SQL generation can produce valid-but-wrong queries — correct syntax, wrong join grain — returning plausible numbers that pass validation; result-shape checks and known-answer tests are the countermeasure. Memory poisoning persists: a malicious or mistaken memory written once influences every future session until superseded, unlike a bad retrieval that affects one answer. Privacy boundaries blur when memories extracted from one user's interactions surface in another's, or when SQL tenant predicates are generated by the model instead of injected by the system. API tools add side-effect risk when a read-intended question triggers a write-capable endpoint. Finally, semantic-layer drift — metric definitions changing in the warehouse — silently changes TAG answers while documents still describe the old definition.

### Decision rules

- If a question asks for counts, aggregates, or current state, then route to TAG against the system of record; never let document RAG improvise numbers.
- If router accuracy per class is below about 90%, then improve routing or compose sources defensively before optimising individual paths.
- If generated SQL touches production tables, then enforce read-only roles, injected tenant predicates, timeouts, and replica reads by construction, not by prompt.
- If memory precision $\pi$ on sampled retrievals is below roughly 0.7, then tighten entity matching and dating before injecting more memories.
- If an answer mixes source types, then label each figure's source and timestamp; unlabelled blends are treated as defects.

### Sources

- [Table-augmented generation for question answering over databases](https://arxiv.org/abs/2408.14717)
- [MemGPT: towards LLMs as operating systems](https://arxiv.org/abs/2310.08560)

## Cheat sheet

- Match grounding to question: documents, memory, SQL/API, computation.
- TAG: schema-aware SQL, validated, read-only, ACL-injected, exact results.
- MAG: dated, provenance-labelled memories; supersession over overwrite.
- Router composes sources; attribution labels per clause.
- Text RAG improvising numbers is the failure this taxonomy prevents.
- Guardrails are source-specific: injection, privacy, freshness.

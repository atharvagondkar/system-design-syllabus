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

## Cheat sheet

- Match grounding to question: documents, memory, SQL/API, computation.
- TAG: schema-aware SQL, validated, read-only, ACL-injected, exact results.
- MAG: dated, provenance-labelled memories; supersession over overwrite.
- Router composes sources; attribution labels per clause.
- Text RAG improvising numbers is the failure this taxonomy prevents.
- Guardrails are source-specific: injection, privacy, freshness.

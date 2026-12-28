---
title: Chunking strategies: semantic, parent–child, contextual retrieval
group: 17 · Latest AI systems design
order: 368
---
# Chunking strategies: semantic, parent–child, contextual retrieval

> 17.4 The RAG family: types & when each wins · Priority P0

## Definition

**Chunking** splits documents into retrievable units; its strategy caps retrieval quality before any model runs. **Fixed-size chunking** cuts by tokens/characters with overlap. **Semantic chunking** splits at meaning boundaries, detected by embedding similarity drops between adjacent sentences. **Parent–child (small-to-big) chunking** indexes small child chunks for precise matching but returns the larger parent passage for context. **Contextual retrieval** (Anthropic's technique) prepends a model-generated context blurb to each chunk before embedding and BM25 indexing, situating the chunk within its document. Structure-aware chunking respects headings, tables, and code blocks instead of cutting through them.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| documents          |     | chunk              |     | embed + index      |
|                    | --> | (semantic/parent-  | --> |                    |
|                    |     | child)             |     |                    |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- contextual retrieval ----+
```

## Intuition

A chunk is a bet on the unit of relevance. Too large: embeddings average over multiple topics, matching blurs, and prompt space is wasted on irrelevant text. Too small: fragments lack the context to be understood or matched — "the limit is 30 days" without saying limit of what. The art is matching chunk granularity to how questions map to documents, and repairing the context that cutting destroys — parent expansion restores surrounding text at answer time, contextual prefixes restore it at index time.

## How it works

**Fixed-size with overlap:** e.g. 512-token chunks, 50–100 token overlap so facts spanning boundaries survive in at least one chunk. Simple, predictable; cuts mid-table and mid-argument. **Recursive/structure-aware:** split by headings, then paragraphs, then sentences, respecting document structure; keep tables and code intact as units where possible. **Semantic:** embed sentences, split where adjacent similarity drops below a threshold; produces coherent chunks of variable size, at embedding cost during ingestion and with threshold sensitivity. **Parent–child:** children of ~128–256 tokens indexed for search; on match, return the ~1,000-token parent (or the full section) to the model. Precision of small, context of large. **Contextual retrieval:** for each chunk, an LLM writes 50–100 tokens situating it ("This chunk is from the 2024 benefits guide, section on parental leave, describing eligibility…"); the blurb is prepended before embedding and lexical indexing. Anthropic reported substantial retrieval-failure reductions combining contextual embeddings with contextual BM25, further improved by reranking — at ingestion cost of one model call per chunk, mitigated by prompt caching of the document.

```
child 200 tokens -> match precision; parent 1000 tokens -> answer context
contextual chunk = [generated situating blurb] + [original chunk] -> embed + BM25
index size scales with chunk count: halving chunk size doubles vectors and ingestion cost
```

Metadata travels with chunks: document ID, section path, page, date, ACL labels — enabling filters and citations. Chunking interacts with everything downstream: embedding model context limits, reranker input size, prompt budget (5 parents × 1,000 tokens = 5k of context), and update cost when documents change.

## Worked example

Hypothetical: a 10,000-document policy corpus, average 4,000 tokens each. Fixed 512-token chunks with overlap → roughly 90,000 chunks. Eval shows recall@5 of 76%; failures cluster on chunks like "employees in this category receive 20 days" — unmatchable without knowing the category. Parent–child (200-token children, section parents) lifts recall@5 to 83% in this illustration, because matching sharpens and returned parents carry the category heading. Contextual prefixes on the children lift it further to 88%, at ingestion cost of 90,000 small model calls — with document-level prompt caching, hypothetically a few hundred dollars once, versus per-query costs forever. The decision: pay at ingestion for permanent retrieval quality, since the corpus changes slowly. For a corpus updated hourly, the calculus flips toward cheaper chunking.

## Comparisons & trade-offs

| Strategy | Match precision | Answer context | Ingestion cost | Best for |
|---|---|---|---|---|
| Fixed-size + overlap | Moderate | Chunk only | Minimal | Baseline, uniform text |
| Structure-aware | Moderate–high | Section-coherent | Low | Headed docs, manuals, code |
| Semantic | High coherence | Variable size | Embedding pass | Narrative text without structure |
| Parent–child | High (small child) | High (large parent) | Moderate | Precise questions, rich docs |
| Contextual retrieval | High | Blurb + chunk | LLM call per chunk | Stable corpora, high value per query |

## Failure modes & traps

- **Cutting through tables/code:** rows separated from headers become nonsense; keep structured units intact with headers repeated.
- **Overlap as cure-all:** large overlap bloats the index with near-duplicates that flood top-k; dedupe at retrieval.
- **Chunks without metadata:** no section path, date, or ACL means no filtering and weak citations.
- **Semantic threshold fragility:** similarity cutoffs tuned on one corpus misbehave on another; validate on samples.
- **Contextual blurbs on volatile corpora:** re-generating blurbs on every update is expensive; match technique to churn.
- **Chunk size copied from a tutorial:** optimal size depends on document structure and question type; eval 2–3 sizes.

## Interview follow-ups

**Q: How do you choose chunk size?** A: By document structure and question granularity, validated by recall@k evals at a few sizes — smaller for precise factoid matching, larger or parent-expanded for context.

**Q: Parent–child versus contextual retrieval?** A: Parent–child restores context at answer time; contextual prefixes restore it at index time, improving both dense and BM25 matching. They compose.

**Q: What breaks with fixed-size chunking?** A: Tables, code, and arguments cut mid-unit; orphan fragments that cannot be matched or understood.

**Q: Ingestion cost concern with contextual retrieval?** A: One small-model call per chunk, reduced by prompt caching; justified for stable, high-value corpora, questionable for high-churn ones.

**Q: How does chunking affect prompt budget?** A: Returned unit size × k is context spend; parent expansion must be budgeted like any other section.

## Deep dive — derivations, edge cases and decision rules

### Overlap, boundaries, and the index-size equation

For a corpus of $T$ tokens chunked at size $c$ with overlap $o$, chunk count is approximately

$$
N \approx \frac{T}{c - o}, \qquad \text{index bytes} \approx N \times d \times b
$$

for embedding dimension $d$ and $b$ bytes per component. Overlap is insurance against boundary cuts: a fact of length $\ell$ tokens survives intact in some chunk with probability rising in $o$, and once $o \geq \ell$ it is guaranteed a home — but the premium is steep, since $o = c/2$ doubles $N$. Parent–child designs break the precision-versus-context tension by decoupling match unit from return unit, at the cost of storing both granularities and deduplicating parents when several children match. Contextual prefixes add a per-chunk ingestion term: total indexing cost becomes $N \times (c_{\text{embed}} + c_{\text{context}})$, where prompt caching of the parent document can cut $c_{\text{context}}$ dramatically because the document tokens are read once per chunk batch rather than once per chunk. Semantic chunking replaces the fixed $c$ with a similarity threshold $\theta$; chunk count then becomes a random variable of corpus style, which complicates capacity planning and makes $\theta$ a per-corpus tuning parameter rather than a constant. Prompt-side, returned context is $k \times c_{\text{returned}}$, so parent size directly taxes every query.

### A second example: API documentation and code comments

Hypothetical: a platform team indexes 2.4 million tokens of API docs plus 800,000 tokens of code comments. Fixed 400-token chunks with 80-token overlap give $N \approx 3.2\text{M}/320 = 10{,}000$ chunks; recall@5 on developer questions is 0.72, with failures concentrated where a parameter table is severed from its heading. Structure-aware splitting that keeps each endpoint section intact, with 150-token children pointing at section parents, lifts recall to 0.85 in this illustration. Sensitivity: halving child size to 75 tokens sharpens matching slightly but doubles child count and increases duplicate-parent returns, so effective distinct evidence in top-5 falls unless deduplication collapses siblings. Adding contextual prefixes to children costs 10,000 small model calls; with document caching that is a one-off expense measured in tens of USD, but the docs regenerate nightly from source, so the bill recurs daily and the freshness window includes prefix regeneration — for this churn profile the team keeps structure-aware parent–child and skips contextual prefixes, reversing the choice a stable corpus would justify.

### Chunking pathologies

Tables are the canonical casualty: rows without headers are uninterpretable, and headers repeated per row-chunk fix matching while inflating size. Code chunked by tokens splits function signatures from bodies; AST-aware splitting is the structural answer. Semantic chunkers over-merge list-like content where adjacent items are similar but independently relevant, and under-merge narrative with deliberate topic shifts. Parent expansion can flood context when one huge section parents many children and several match, returning the same 3,000 tokens repeatedly. Contextual blurbs occasionally hallucinate the situating detail — wrong product version, wrong jurisdiction — and then embedding and BM25 both index the error, making the chunk confidently retrievable for the wrong question. Metadata loss is silent: chunks stripped of date or ACL labels cannot be filtered, and no downstream stage can restore that.

### Decision rules

- If documents have reliable structure (headings, sections, AST), then split on structure first and treat fixed-size as fallback for unstructured residue.
- If overlap $o$ exceeds about 25% of chunk size $c$, then justify it with boundary-failure measurements, since index size grows as $1/(c-o)$.
- If returned parents would exceed roughly a third of the context budget at target $k$, then shrink parents, reduce $k$, or compress after retrieval.
- If corpus churn re-indexes more than about 10% of chunks weekly, then favour cheap chunking over per-chunk contextual generation.
- If eval failures show orphan fragments ("the limit is 30 days" without a subject), then add parent expansion or contextual prefixes before tuning anything else.

### Sources

- [Anthropic: introducing contextual retrieval](https://www.anthropic.com/news/contextual-retrieval)
- [LlamaIndex node parsers documentation](https://docs.llamaindex.ai/en/stable/module_guides/loading/node_parsers/)

## Cheat sheet

- Chunk = unit of relevance; too big blurs, too small orphans.
- Structure-aware first: headings, tables, code kept intact.
- Parent–child: match small, return large.
- Contextual retrieval: generated situating blurb prepended pre-embedding/BM25.
- Metadata (section, date, ACL) on every chunk.
- Tune size by recall eval, not tutorial defaults.

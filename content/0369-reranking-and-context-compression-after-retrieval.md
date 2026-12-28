---
title: Reranking and context compression after retrieval
group: 17 · Latest AI systems design
order: 369
---
# Reranking and context compression after retrieval

> 17.4 The RAG family: types & when each wins · Priority P1

## Definition

**Reranking** reorders retrieved candidates with a stronger, slower model than the first-stage retriever: typically a **cross-encoder** that reads query and passage together and outputs a relevance score, applied to the top 50–200 candidates to select the 5–10 that enter the prompt. **Context compression** then shrinks what enters the prompt — extracting relevant sentences, summarising chunks, or dropping redundancy — so the generation model sees dense evidence instead of bulk. Together they are the post-retrieval quality stage: retrieval optimises recall, reranking optimises precision at the top, compression optimises context spend.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| candidate chunks   | --> | reranker           | --> | compress context   |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- answer with citations ----+
```

## Intuition

First-stage retrieval (BM25, dense) scores query and document independently or lexically — fast enough for millions of documents, too crude to judge true relevance. A cross-encoder attends over both texts jointly, catching negation, entity match, and whether the passage actually answers the question. It is far too slow for the full corpus but perfect for reordering a shortlist. Compression then recognises that even a relevant 1,000-token chunk may contain 80 relevant tokens; paying prompt space and attention for the other 920 is waste that also dilutes grounding.

## How it works

**Pipeline:** hybrid retrieval returns top-N (N=50–200) → cross-encoder scores each (query, chunk) pair → sort → take top-k (k=5–10) → optionally compress → assemble prompt with citations. Cross-encoders are usually small transformer models (hundreds of millions of parameters) or API rerankers; latency is roughly linear in N, so N is a budget knob. LLM-as-reranker (listwise prompting) is stronger but slower and costlier; reserved for high-value queries. Late-interaction models (ColBERT) sit between bi-encoder and cross-encoder in cost/quality.

**Compression techniques:** extractive — select sentences most relevant to the query (embedding similarity or a small model); abstractive — summarise each chunk conditioned on the query; deduplication — drop near-identical chunks from overlapping sources; and ordering — place strongest evidence at context edges where attention is reliable. Compression must preserve citation mapping: every compressed fragment still points to its source chunk.

```
retrieve top-100 (recall) -> cross-encoder rerank -> top-8 (precision)
-> compress each to relevant extract -> prompt (~8 x 150 tokens vs 8 x 800)
metrics: recall@100 (stage 1), precision@8 / nDCG (rerank), faithfulness (generation)
```

**Failure accounting:** if the right chunk is not in top-N, reranking cannot save it — stage-1 recall bounds everything. If reranking promotes fluent-but-wrong chunks, precision metrics on labelled data expose it. Compression errors are silent: dropping the qualifying sentence ("except for contractors") inverts meaning, so compression needs its own eval.

## Worked example

Hypothetical: policy QA, hybrid retrieval recall@100 = 94%, but precision@5 only 58% — the right clause is usually retrieved, buried under near-miss chunks. Adding a cross-encoder reranker over top-100 lifts precision@5 to 84% and answer correctness from 71% to 85% in this illustration, at a hypothetical added latency of 90ms and small per-query cost. Context compression then extracts query-relevant sentences from the top-8 chunks: prompt evidence falls from ~6,400 to ~1,600 tokens, cutting generation input cost and reducing distraction errors. Total added latency ~150ms against a large correctness gain — the standard production trade. If recall@100 were only 70%, the same reranker would cap out far lower; fix stage 1 first.

## Comparisons & trade-offs

| Stage/technique | Optimises | Cost | Limit |
|---|---|---|---|
| Hybrid retrieval top-100 | Recall | Milliseconds, index infra | Crude relevance judgement |
| Cross-encoder rerank | Precision@k | ~50–200ms, per-pair compute | Cannot recover missing candidates |
| LLM listwise rerank | Precision, reasoning | Seconds, token cost | Latency/cost for high volume |
| Extractive compression | Context spend | Small model/embedding pass | May drop qualifiers |
| Abstractive compression | Context spend, readability | Generation call | Hallucination risk in summary |
| Deduplication | Diversity of evidence | Cheap similarity checks | Threshold tuning |

## Failure modes & traps

- **Reranking a shallow shortlist:** top-10 reranked cannot fix recall; retrieve deep (50–200), rerank to shallow.
- **Compression dropping qualifiers:** exceptions and negations live in subordinate sentences; eval compression separately.
- **Losing citation mapping:** compressed fragments must retain source pointers or grounding claims collapse.
- **Reranker domain mismatch:** a general reranker may undervalue domain terminology; eval on labelled in-domain data.
- **Latency stacking:** rewrite + retrieve + rerank + compress + generate must fit the budget end-to-end.
- **Precision metrics without answer metrics:** reranking gains should show up in answer correctness, not only nDCG.

## Interview follow-ups

**Q: Why not cross-encode the whole corpus?** A: Cross-encoders score pairs jointly — millions of pairs per query is infeasible. Bi-encoders/BM25 shortlist, cross-encoder judges the shortlist.

**Q: How deep should stage-1 retrieval go?** A: Deep enough that recall@N is high (50–200 typical), balanced against reranker latency which scales with N.

**Q: Compression or just fewer chunks?** A: Fewer chunks risks losing evidence; compression keeps breadth while cutting bulk — but validate qualifier retention.

**Q: LLM reranker versus cross-encoder?** A: Cross-encoder for volume/latency; LLM listwise for high-value, reasoning-heavy ranking where seconds are acceptable.

**Q: What bounds reranking gains?** A: Stage-1 recall@N. Measure it first; fix retrieval before polishing order.

## Deep dive — derivations, edge cases and decision rules

### Reranking depth is a latency-throughput equation

A cross-encoder scoring $N$ candidates per query, each pair costing $t$ milliseconds of accelerator time at batch efficiency $\eta$, adds latency roughly

$$
L_{\text{rerank}} \approx \frac{N \times t}{\eta(\text{batch})}, \qquad \text{throughput} \approx \frac{\eta}{N t} \ \text{queries/sec/GPU}
$$

Batching is the lever: scoring pairs one at a time wastes the accelerator, while batching across candidates — and across concurrent queries — raises $\eta$ severalfold, at the cost of queueing delay for the first query in a batch. Quality versus $N$ is concave: recall@N of stage one rises steeply then flattens, so reranking 200 instead of 100 candidates typically buys a fraction of the gain that 50-to-100 bought, while latency doubles. Compression has its own arithmetic. If top-$k$ chunks average $c$ tokens and extraction keeps a fraction $\phi$, prompt evidence falls from $kc$ to $\phi kc$; at input price $p$ per token and query volume $Q$, daily saving is $Q p k c (1-\phi)$, which must exceed compressor compute plus the cost of its errors. The error term is not symmetric: dropping a qualifier can flip an answer's meaning, so compression quality should be measured as answer-change rate, not token reduction.

### A second example: earnings-filing question answering

Hypothetical: analysts query 60,000 earnings filings; hybrid retrieval recall@100 is 0.93, precision@5 only 0.52 because boilerplate risk-factor chunks match everything. A cross-encoder reranking 100 candidates at an effective 0.9 ms per pair batched adds about 90 ms and lifts precision@5 to 0.81. Sensitivity: raising $N$ to 300 triples rerank latency to roughly 270 ms for perhaps two more precision points, breaching the interactive budget; cutting $N$ to 40 halves latency but caps recall@40 near 0.86, and final answer correctness drops more than the latency saving is worth during earnings season. Compression then extracts relevant sentences from the top 8 chunks: evidence falls from about 7,200 to 1,900 tokens. At 30,000 queries a day and hypothetical input pricing, that saving dwarfs the small extractor's cost — but when extraction is made aggressive ($\phi = 0.15$), answers start losing "excluding one-time charges" qualifiers, and correctness falls despite cheaper prompts, marking the compression floor.

### Post-retrieval failure modes

Rerankers inherit training distribution: a model tuned on web search may rank fluent marketing copy above terse contractual clauses. Score calibration is another trap — cross-encoder scores are comparable within a query, not across queries, so thresholding them globally to decide "no good evidence" needs per-domain calibration. Listwise LLM rerankers add position bias and non-determinism, and their cost scales with candidate text length, punishing exactly the deep shortlists that help most. Compression by summarisation can merge figures from different chunks into a single invented number, and extractive methods can sever a pronoun from its antecedent. Deduplication thresholds cut both ways: too lax and near-duplicates crowd out diverse evidence; too strict and legitimately corroborating sources collapse into one. Ordering effects persist after reranking — strongest evidence buried mid-context is attended less reliably than evidence at the edges.

### Decision rules

- If stage-one recall@N is below about 0.85, then fix retrieval depth or quality before buying a stronger reranker.
- If doubling $N$ gains under one precision point on evals while doubling rerank latency, then keep the smaller $N$.
- If reranker p95 latency exceeds roughly 25% of the end-to-end budget, then batch across queries, shrink candidate text, or use a smaller model.
- If compression raises answer-change rate on a labelled set by more than the token saving justifies, then raise $\phi$ or restrict compression to deduplication only.
- If scores will gate abstention, then calibrate thresholds per domain on labelled data; never reuse raw cross-encoder cutoffs across corpora.

### Sources

- [Sentence Transformers cross-encoder documentation](https://www.sbert.net/docs/cross_encoder/overview.html)
- [Cohere reranking documentation](https://docs.cohere.com/docs/reranking)

## Cheat sheet

- Retrieve for recall (top-50–200), rerank for precision (top-5–10), compress for context spend.
- Cross-encoder reads query+passage jointly; too slow for corpus, ideal for shortlist.
- Compression: extractive/abstractive/dedupe; preserve citations and qualifiers.
- Stage-1 recall@N caps all downstream quality.
- Budget end-to-end latency across rewrite/retrieve/rerank/compress/generate.
- Validate with precision@k and answer correctness, not vibes.

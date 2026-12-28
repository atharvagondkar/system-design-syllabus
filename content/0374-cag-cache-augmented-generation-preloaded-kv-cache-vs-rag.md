---
title: CAG: cache-augmented generation — preloaded KV cache vs RAG
group: 17 · Latest AI systems design
order: 374
---
# CAG: cache-augmented generation — preloaded KV cache vs RAG

> 17.4 The RAG family: types & when each wins · Priority P1

## Definition

**Cache-Augmented Generation (CAG)** preloads a corpus into the model's **KV cache** — the key/value tensors computed when the model processes input tokens — so questions are answered against that cached context without retrieval. The corpus is processed once, its KV cache stored (and possibly reused across sessions/requests), and each query appends only the question, attending over the preloaded knowledge. It is the extreme of long-context: instead of retrieving relevant chunks per query, keep everything in context, but avoid recomputing the corpus prefix on every request by caching its KV state.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| corpus (preloaded) | --> | KV cache (CAG)     | --> | generate           |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- vs RAG retrieval ----+
```

## Intuition

RAG exists because context was small and recomputation expensive. As windows grew to hundreds of thousands or millions of tokens, a bounded corpus — a product manual, a codebase, a contract set — can simply live in context, eliminating retrieval misses entirely: the model sees everything, including the chunk retrieval would have ranked 51st. CAG's insight is economic: prefill cost for a large corpus is paid once and cached, so per-query cost approaches question-plus-generation. The constraints are equally clear: the corpus must fit, KV cache memory is large, and any corpus change invalidates the cache.

## How it works

**Mechanics:** tokenise corpus, run prefill, persist KV cache (GPU memory, CPU RAM, or disk tiers). Query: load/attach cache, prefill only the question tokens, decode the answer attending over full corpus. With prefix caching in serving stacks (vLLM, SGLang RadixAttention), the shared corpus prefix is naturally reused across requests — CAG is largely a disciplined use of prefix caching with a corpus-sized prefix.

**Sizing:** KV cache memory per token depends on model architecture: layers × KV heads × head dim × 2 (K and V) × bytes. For a hypothetical 70B-class model with grouped-query attention, order of magnitude is a few hundred KB per token in fp16 — so a 500k-token corpus implies tens to hundreds of GB of KV cache, forcing quantised KV (int8/fp8) or tiered storage, and limiting concurrent sessions sharing versus copying cache.

```
KV bytes/token = layers x kv_heads x head_dim x 2 x bytes_per_element
corpus 500k tokens x ~0.3 MB/token (hypothetical) = ~150 GB -> quantise/tier or shrink corpus
per-query cost: prefill(question) + decode(answer) attending over cached corpus
cache invalidation: any corpus edit -> recompute affected prefix (append-only edits are cheap)
```

**Freshness:** append-only updates can extend the cache; edits in the middle invalidate everything after the edit point. **Multi-tenancy:** per-tenant corpora mean per-tenant caches — memory multiplies; shared corpora amortise beautifully. **Quality:** full-context attention avoids retrieval misses but suffers lost-in-the-middle dilution and lacks citations unless the corpus is structured with markers the model can reference.

## Worked example

Hypothetical: a support assistant over a 300k-token product documentation set that changes weekly. RAG version: retrieval recall@5 of 90% caps answer quality; 10% of questions miss the governing passage. CAG version: corpus prefilled once per release, KV cache held in GPU/CPU tiered memory, each query prefills ~200 question tokens. If prefill of 300k tokens costs, hypothetically, the equivalent of 300k input tokens once, and 20,000 queries/week follow, amortised prefill per query is 15 tokens — negligible. The binding constraints are memory (holding the cache), decode latency attending over 300k tokens, and weekly cache rebuilds. Decision: CAG wins while corpus fits comfortably and churn is low; at 5M tokens or hourly updates, hybrid RAG wins. Hypothetical numbers, real trade shape.

## Comparisons & trade-offs

| Dimension | CAG (preloaded KV) | RAG (retrieve per query) |
|---|---|---|
| Retrieval misses | None — full corpus visible | Bounded by recall@k |
| Corpus size limit | Context window + KV memory | Effectively unbounded |
| Freshness | Cache rebuild on edits | Re-index changed chunks |
| Per-query cost | Question prefill + decode over huge context | Retrieval + small-context generation |
| Citations | Weak unless corpus marked up | Natural per-chunk citations |
| Multi-tenancy | Cache per tenant corpus | Shared index with ACL filters |
| Latency | Decode attends over full corpus | Small prompt, faster decode |

## Failure modes & traps

- **KV memory underestimation:** cache size, not token count, is the real limit; compute bytes/token for your model.
- **Stale cache:** corpus updated, cache not rebuilt, answers cite superseded content with full confidence.
- **Lost-in-the-middle at scale:** everything visible does not mean everything attended; structure corpus with clear headings/markers.
- **Per-tenant cache explosion:** private corpora multiply memory; tiering and eviction policies required.
- **No citation design:** answers without provenance fail audit needs that RAG satisfies naturally.
- **Decode latency surprise:** attending over 500k tokens per generated token is slow; measure tokens/second at full context.

## Interview follow-ups

**Q: When does CAG beat RAG?** A: Bounded, stable corpus that fits context, high query volume to amortise prefill, and retrieval misses are the dominant error.

**Q: What limits CAG scale?** A: KV cache memory (bytes/token × corpus tokens), decode latency over huge context, and cache invalidation on edits.

**Q: How does CAG relate to prefix caching?** A: It is prefix caching with a corpus-sized shared prefix; serving stacks reuse the KV state across requests.

**Q: Freshness strategy?** A: Append-only extensions where possible; scheduled rebuilds for edits; version the cache with the corpus release.

**Q: Can CAG and RAG combine?** A: Yes — preload stable core knowledge in cache, retrieve volatile or huge tail content per query.

## Deep dive — derivations, edge cases and decision rules

### Decode cost, not prefill, is the recurring bill

CAG discussions emphasise amortised prefill, but every generated token attends over the whole cached corpus. With corpus length $L$ tokens, question $q$, and answer $a$, per-query attention work scales as

$$
W_{\text{CAG}} \approx a (L + q) + \text{prefill}(q), \qquad W_{\text{RAG}} \approx a (k c + q) + \text{prefill}(k c)
$$

for $k$ retrieved chunks of $c$ tokens. When $L = 400{,}000$ and $kc = 4{,}000$, decode attention per token is roughly a hundredfold larger under CAG; KV-cache reads from memory bandwidth, not arithmetic, usually bind first, so tokens-per-second falls accordingly. KV memory sets the other wall: bytes per token $= \text{layers} \times \text{kv\_heads} \times \text{head\_dim} \times 2 \times b$. A model with 80 layers, 8 KV heads, head dim 128, fp16 storage gives $80 \times 8 \times 128 \times 2 \times 2 \approx 328$ KB per token; a 400k-token corpus then needs about 131 GB of KV cache — beyond one GPU, forcing fp8 quantisation (about 65 GB), tensor-parallel sharding, or CPU-tiered cache with slower decode. Edit position matters too: changing token position $x$ in the corpus invalidates cache from $x$ onward, so an edit at 10% depth costs 90% of a rebuild, while appends cost almost nothing.

### A second example: per-client contract review

Hypothetical: a law firm preloads each client's contract set, averaging 180,000 tokens, and lawyers ask about 40 questions per client per week. Prefill amortisation is excellent: one 180k prefill serves 40 questions. The binding constraints are elsewhere. Holding caches for 60 active clients at roughly 59 GB each in fp16 is impossible; fp8 halves that to about 30 GB per client, still forcing an eviction policy where only a handful of client caches stay resident and others reload from CPU RAM or disk, adding tens of seconds on first question after eviction. Sensitivity: if questions per client fall to 4 per week, prefill amortisation weakens and RAG over the same contracts — indexing once, retrieving per question — wins on cost while losing some cross-clause synthesis quality. If contracts are amended mid-matter with edits early in the corpus, cache invalidation repeatedly destroys the amortisation; structuring the preload so volatile documents sit at the end converts most edits into cheap suffix recomputes.

### CAG-specific hazards

Lost-in-the-middle dilution grows with $L$: visibility is not attention, and facts buried mid-corpus are recalled less reliably than identical facts near the edges, so corpus ordering becomes a quality lever. Citation weakness is structural — without chunk boundaries and IDs woven into the preload, answers cannot point to sources, failing audit needs. Cache sharing across tenants is a confidentiality hazard if prefix-cache reuse crosses trust boundaries; salting or isolation per tenant is required. Model or tokenizer upgrades invalidate every cache simultaneously, creating a rebuild thundering herd. Quantised KV caches trade recall subtly: fp8 or int8 KV can degrade exact-number recall in long corpora, which matters precisely in contract and financial settings. Finally, a stale cache answers with full confidence from superseded text, and nothing in the generation signals the vintage unless version markers are preloaded and cited.

### Decision rules

- If $L$ exceeds roughly 50 times the RAG context $kc$ and decode latency matters, then measure tokens-per-second at full $L$ before committing to CAG.
- If KV bytes for the corpus exceed about half of available accelerator memory, then quantise KV, shard, or shrink the preload to a stable core plus retrieval.
- If edits land early in the corpus more than rarely, then order volatile material last or choose RAG; invalidation will eat the amortisation.
- If per-tenant corpora multiply caches beyond resident capacity, then design eviction and reload latency explicitly, or share only the common prefix.
- If citations are mandatory, then embed section markers in the preload and verify citation accuracy, or stay with chunk-based retrieval.

### Sources

- [Don't do RAG: when cache-augmented generation is all you need](https://arxiv.org/abs/2412.15605)
- [vLLM automatic prefix caching](https://docs.vllm.ai/en/v0.34.0/features/automatic_prefix_caching/)

## Cheat sheet

- CAG: corpus prefilled once into KV cache; queries attend over everything.
- No retrieval misses; limits are KV memory, decode latency, invalidation.
- KV bytes/token = layers × KV heads × head dim × 2 × bytes.
- Amortises with high query volume and low churn.
- Weak citations unless corpus is marked up; lost-in-the-middle still applies.
- Hybrid: cached core + retrieved tail.

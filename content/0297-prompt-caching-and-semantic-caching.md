---
title: Prompt caching and semantic caching
group: 15 · AI/ML system design
order: 297
---
# Prompt caching and semantic caching

> 15.1 LLM inference serving · Priority P1

## Definition

Prompt (prefix) caching reuses KV-cache computation for repeated prompt prefixes — system prompts, tool definitions, few-shot examples, shared documents — so only the uncached suffix is prefilled. Semantic caching goes further: embedding incoming prompts and returning a previous response when a sufficiently similar prompt was answered before. The first is exact and safe; the second is approximate and a correctness risk managed by similarity thresholds and scope restrictions.

## Intuition

Production prompts are mostly repetition: the same 2,000-token system prompt and tool schemas precede every request, and users ask near-identical questions. Recomputing identical prefixes is burning GPU on known answers. Prefix caching exploits exact repetition in the computation; semantic caching exploits approximate repetition in the question — with correspondingly different risk.

## Diagram

```
[Prompt prefix] --> [Prefix/KV cache: exact match] --> [Skip prefill]
[Similar query] --> [Semantic cache: embedding match] --> [Cached answer]
        never semantic-cache personalised/permissioned answers
```

## How it works / Formal theory

Prefix caching hashes KV blocks by token content and position; a new request matching cached prefix blocks reuses them, prefilling only the remainder. Providers expose this as discounted cached-input tokens with TTLs (minutes), requiring prefix stability: dynamic content (timestamps, user names) placed early destroys match; prompt structure should be static-first, variable-last. Cache affinity routing sends requests sharing prefixes to replicas holding them. Economics:

```
prefill saving = cached_tokens / total_prompt_tokens of prefill compute & TTFT
hit requires exact token-prefix match; one changed token invalidates suffix
semantic cache: hit if cosine(embed(q), embed(q_cached)) >= threshold (e.g. 0.95+)
  false-hit cost = wrong/stale answer served confidently
  scope keys: tenant, model version, system prompt version, locale, freshness class
```

Semantic cache design: embed query, ANN search over cached entries within scope, threshold tuned on labelled pairs, TTL by volatility, invalidation hooks when underlying data changes. Safe domains: FAQ, documentation Q&A, classification of similar inputs. Dangerous: personalised, time-sensitive, numerical, or permission-dependent answers. Cache poisoning — an attacker seeding a wrong answer for a common query — requires write controls and provenance. Both caches need hit-rate, saved-token, and quality-incident metrics; a cache without measurement is a liability with good PR.

## Worked example

Hypothetical: support assistant, prompt = 1,800-token system/tool prefix + 600-token retrieved context + 100-token user question = 2,500 tokens, 500 req/s. Prefix cache hit on system prompt (stable) saves 72% of prefill tokens; TTFT drops proportionally on the prefill component, fleet prefill capacity need falls ~3x for this workload. Restructuring prompt to put retrieved context after a stable instruction block raises hit rate further; moving a per-request timestamp from top to bottom was the single biggest fix. Semantic layer: FAQ-style questions repeat; hypothetical 35% of queries match cached answers at threshold 0.96 within tenant scope, skipping generation entirely — but evaluation on labelled pairs shows 1.5% of hits are subtly wrong (similar question, different product version), so scope keys add product version and threshold rises to 0.98, hit rate 28%, false-hit 0.3% with feedback-button monitoring. Combined hypothetical saving: ~55% of inference cost for this workload, quality-gated.

## Comparisons & trade-offs

| Cache | Match type | Saving | Risk | Invalidation |
| --- | --- | --- | --- | --- |
| Prefix/KV cache | Exact tokens | Prefill compute, TTFT | Minimal | TTL, model version |
| Provider prompt cache | Exact prefix | Discounted input tokens | Minimal | Provider TTL |
| Semantic response cache | Embedding similarity | Whole generation | Wrong/stale answers | TTL + data-change hooks |
| Exact response cache | Identical prompt hash | Whole generation | Staleness only | TTL |
| Retrieval cache | Cached documents | Embedding/search cost | Stale context | Source versioning |

## Failure modes & traps

- **Unstable prefix**: timestamps, session IDs, or shuffled tool order early in prompt collapsing hit rate to near zero.
- **Semantic false hits** serving another context's answer — personalised or permission-scoped data leaking across users if scope keys are sloppy. This is a security bug, not a quality bug.
- **Staleness**: cached answers outliving policy/price/product changes; TTLs and invalidation tied to source versions.
- **Cache poisoning** via crafted queries seeding bad canonical answers.
- **Threshold cargo-culting**: 0.95 copied from a blog without labelled-pair evaluation on your traffic.
- **Model/version drift**: cached responses from old model served after upgrade; version in cache key.
- Measuring hit rate without measuring false-hit rate and saved cost.

## Interview follow-ups

**Q: How do you structure prompts for prefix caching?** A: Static system/tools/examples first, retrieved context next, user turn last; no volatile fields early; consistent serialisation.
**Q: Semantic cache safety controls?** A: Strict scope keys (tenant, permissions, version), high threshold tuned on labelled data, TTL, exclusion of personalised/time-sensitive intents, feedback monitoring.
**Q: Prefix cache vs semantic cache — choose?** A: Prefix always (exact, safe); semantic only where repetition is high and wrong-answer cost is low and measured.
**Q: Cache affinity routing trade-off?** A: Routing to cache-holding replica saves prefill but can imbalance load; consistent hashing with load-aware spillover.
**Q: How do providers price cached tokens and why?** A: Discounted input rate reflecting saved prefill compute; design prompts to maximise cached fraction.

## Deep dive — derivations, edge cases and decision rules

Prefix-cache value follows from where a prompt's tokens sit, not just how many repeat. Prefill cost is roughly linear in uncached tokens for the MLP and projection work but attention adds a quadratic term: processing a suffix of length $u$ attending over a cached prefix of length $p$ still computes attention scores between suffix queries and all $p+u$ keys. So caching a 90% prefix does not remove 90% of prefill latency; the remaining suffix pays cross-attention over the full context. If $a$ is per-token linear cost and $b$ per-pair attention cost, prefill time with cached prefix $p$ and suffix $u$ is approximately:

$$T(p,u) \approx a u + b u (p+u), \qquad \mathrm{saving} = 1 - \frac{T(p,u)}{T(0,p+u)}$$

For long contexts the $b u p$ term dominates, which is why providers discount cached tokens heavily yet TTFT improvements saturate, and why keeping the uncached suffix short matters as much as maximising cached length. Semantic caching has a different derivation: expected value equals hit rate times generation cost saved, minus false-hit rate times cost of a wrong answer, minus embedding and ANN lookup cost on every query including misses. Because lookup cost is paid always and savings only on hits, a semantic cache with low hit rate is a tax; because false-hit cost is denominated in trust, refunds, or safety rather than tokens, the break-even threshold is usually set by risk, not compute. Threshold choice is a receiver-operating-characteristic problem on labelled pairs, and the curve shifts with embedding model, language, and domain, so thresholds do not transfer between deployments.

Second quantified example (hypothetical): a travel-booking assistant, prompt 3,200 tokens of which 2,600 are stable instructions and tool schemas, 600 vary per request, at 220 requests/s. Prefix caching removes 81% of prompt tokens from prefill; using the formula with attention share significant at this length, TTFT prefill component falls by a hypothetical 68%, and prefill fleet need drops from 22 GPUs to about 8. A semantic layer over destination FAQs sees 18% hit rate at threshold 0.97, saving whole generations on those queries. Sensitivity check: if a prompt redesign moves a per-user loyalty block of 300 tokens ahead of the stable section, cacheable prefix collapses to near zero until restructured — hit rate is a prompt-layout property, not a traffic property. If semantic threshold is loosened to 0.93 and hit rate doubles to 36%, but labelled evaluation shows false hits rising from 0.4% to 3.1% of hits, then wrong-answer servings rise from about 0.07% to 1.1% of all queries, likely swamping the extra compute saving. If TTL halves, hit rate falls for slowly repeating queries while staleness risk falls with it, trading cost for freshness explicitly.

Edge cases beyond the usual list: cache write premiums mean a prefix used once costs more than no caching, so one-off long documents should not be marked cacheable where providers charge for writes. Concurrent first requests with the same new prefix all miss and duplicate prefill, a thundering-herd effect at deploy time when templates change. Tool-schema serialisation order from JSON libraries can vary between services, producing semantically identical but token-different prefixes that never match. Semantic caches keyed without locale serve answers in the wrong language or currency with high embedding similarity. Finally, cached responses can embed citations or prices that were correct at write time, and invalidation must follow source-data versioning, not just time.

Decision rules: if a stable prefix exceeds roughly a thousand tokens and repeats within TTL, then enable prefix caching and restructure prompts static-first, because savings are exact and risk-free. If prompts are mostly unique, then skip provider cache writes where they carry a premium, because paying to cache single-use prefixes loses money. If wrong-answer cost is high or answers are personalised, then do not semantic-cache regardless of hit rate, because false-hit cost dominates the equation. If semantic caching is used, then tune threshold on labelled pairs from your own traffic and scope by tenant, version, and locale, because imported thresholds misprice risk. If hit rate drops after a release, then diff prompt serialisation before blaming traffic, because layout changes are the usual cause.

### Sources

- [Claude API documentation: Prompt caching](https://platform.claude.com/docs/en/build-with-claude/prompt-caching)
- [vLLM automatic prefix caching documentation](https://docs.vllm.ai/en/v0.34.0/features/automatic_prefix_caching/)

## Cheat sheet

- Prefix cache: exact-match KV reuse; static-first prompt structure; route for affinity.
- Saving ∝ cached fraction of prompt; TTFT and prefill fleet both shrink.
- Semantic cache: similarity threshold + strict scope keys + TTL; false hits are the price.
- Version model/system prompt in keys; invalidate on source changes.
- Tune thresholds on labelled pairs; monitor hit rate and false-hit rate.
- Never semantic-cache personalised, permissioned, or volatile answers.

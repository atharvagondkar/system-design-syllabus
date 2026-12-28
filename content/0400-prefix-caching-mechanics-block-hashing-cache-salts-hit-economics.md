---
title: Prefix caching mechanics: block hashing, cache salts, hit economics
group: 17 · Latest AI systems design
order: 400
---
# Prefix caching mechanics: block hashing, cache salts, hit economics

## Definition
Prefix caching reuses KV-cache computation for shared prompt prefixes across requests: if a new request begins with the same tokens as a previous one (system prompt, few-shot examples, shared document, conversation history), the engine skips prefill for those tokens and reuses stored KV blocks. In vLLM-style paged designs, blocks are identified by hashing their token contents (chained with parent block hashes), reference-counted, and evicted LRU when memory is needed. Cache salts are per-tenant/request namespace keys mixed into hashes to isolate sharing where reuse would leak information.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| prompt prefix      |     | block hash + cache |     | KV cache hit/miss  |
|                    | --> | salt               | --> |                    |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- hit economics ----+
```

## Intuition
Most production prompts share large prefixes: identical system prompts, tool definitions, retrieved documents, multi-turn history. Recomputing their KV for every request is burning GPU on identical arithmetic. Prefix caching converts that repeated compute into memory lookups — but shared caches create correctness, isolation and timing-side-channel questions that must be designed, not discovered.

## How it works / Formal theory
Mechanics: the token sequence is divided into blocks (e.g. 16 tokens). Each block's hash combines its token ids with the hash of the preceding block, so identical text at different positions or after different prefixes hashes differently — reuse is valid only for true common prefixes. On request arrival, the engine walks blocks from the start, matching hashes to cached blocks, and prefills only the unmatched suffix. Blocks are reference-counted while in use; unreferenced blocks sit in an eviction pool (LRU) until memory pressure reclaims them. Partial final blocks are not shared until filled, since their contents may diverge.

Hit economics:

```
saved_prefill_tokens = matched_prefix_length
TTFT_saved ≈ matched_tokens / prefill_tokens_per_sec
capacity_gain ≈ 1 / (1 - hit_token_fraction)   # rough, prefill-bound regimes
cost: KV memory held for cached blocks vs blocks available for running requests
```

Hit rate depends on prompt structure: stable shared prefix first, dynamic content last. Putting a timestamp, user name or request id at the front destroys all downstream matching — the single most common self-inflicted wound. Routing matters too: requests sharing prefixes should land on the same replica (consistent hashing / prefix-aware routing) or hits scatter across the fleet.

Isolation and salts: in multi-tenant serving, cross-tenant prefix hits can leak existence/timing information (a fast TTFT reveals someone cached that prefix) and, in buggy implementations, content. Cache salts namespace hashes per tenant or trust domain, sacrificing cross-tenant hits for isolation. Within a tenant, sharing is usually desired. Also consider: cached blocks must be invalidated correctly when model/adapter changes — keying by model identity is essential in multi-model serving.

## Worked example
Hypothetical: a support agent prompt = 2,800-token system+tools prefix, 600-token retrieved context (semi-shared), 200-token user turn. Initially a per-request session id sits in the first line; hit rate 4%. Restructuring prompts (static prefix first, session id moved into the user turn) and enabling prefix-aware routing lifts matched tokens to ~2,600/request average. Prefill load falls ~68%, TTFT p95 from 1.9s to 0.7s, and peak fleet requirement drops from 14 to 9 GPUs. Multi-tenancy: enterprise tenants get per-tenant salts (hit rate within tenant stays high; cross-tenant sharing disabled), accepting slightly lower aggregate hits for isolation. Monitoring: hit-token fraction, matched-length distribution, eviction rate — a hit-rate drop alert later catches a prompt-template regression within an hour.

Cache warming and persistence are operational extensions: pre-populating shared prefixes at replica startup avoids cold-start TTFT spikes after deploys, and persisting cache blocks to CPU/disk tiers lets restarts and scale-out events retain hit rates. Both need the same isolation discipline as the live cache — warmed or persisted blocks carry tenant and model identity. Measure cold vs warm TTFT separately so deploy impact is visible and warming effectiveness can be verified rather than assumed.

## Comparisons & trade-offs
| Design choice | Hit rate | Isolation | Risk |
|---|---|---|---|
| Global shared cache | Highest | None | Timing leaks across tenants |
| Per-tenant salt | High within tenant | Strong | Lower aggregate sharing |
| Per-request salt (no sharing) | Zero | Maximum | Pays full prefill always |
| Prefix-aware routing | Higher effective hits | Neutral | Load imbalance if hot prefix |
| Random routing | Hits scattered | Neutral | Cache duplicated per replica |

## Failure modes & traps
- Dynamic fields early in the prompt silently zeroing hit rate.
- Reporting request hit rate instead of token hit fraction; matching 16 tokens of 4,000 is not a hit that matters.
- Cache memory starving running requests, causing preemptions that erase prefill savings.
- Cross-tenant sharing without salts in regulated contexts; timing side channels.
- Stale blocks reused across model/LoRA changes due to incomplete cache keying.
- Hot-prefix routing imbalance overloading one replica while others idle.

## Interview follow-ups
**Q: How does block hashing ensure correctness?** A: Hash chains include parent hash, so a block matches only if the entire preceding prefix matches; partial blocks are not shared.
**Q: Why salts?** A: Namespace isolation between tenants/trust domains, preventing cross-tenant reuse and timing leakage, at some hit-rate cost.
**Q: Prompt design rules for caching?** A: Static shared content first, dynamic content last; stable tool/system text; avoid timestamps/ids up front.
**Q: Hit rate dropped after a deploy — checks?** A: Prompt template diff, routing changes, cache memory/eviction pressure, model keying.
**Q: When is prefix caching not worth it?** A: Little shared prefix, memory-constrained serving where cache blocks cause preemptions, or strict isolation requirements.

## Deep dive — derivations, edge cases and decision rules

### Break-even hit fraction

Prefix caching pays when saved prefill exceeds the opportunity cost of the memory holding cached blocks. Let a request have $n$ prompt tokens, matched prefix $m$, and prefill rate $R$ tokens per second. Time saved is $m/R$, but the cached blocks occupy $m$ tokens of KV space that could otherwise hold running requests. If KV space is the binding constraint, the relevant comparison is throughput: caching raises effective capacity only when the prefill work avoided per unit time exceeds the concurrency lost to retained blocks. A compact break-even statement is

$$
\frac{m}{n} \;>\; \frac{\text{decode capacity displaced by retained blocks}}{\text{prefill capacity consumed without caching}},
$$

which explains why the same hit rate is valuable on a prefill-bound fleet and harmful on a decode-bound, KV-starved one. Block granularity adds quantisation loss: with 16-token blocks, a shared prefix of 5,410 tokens matches only 5,408, trivial here, but short shared prefixes lose proportionally more, and a one-token difference early in the prompt invalidates every downstream block because hashes chain.

Consider a hypothetical invoice-extraction service whose prompt contains 5,400 tokens of schema, examples and validation rules, then 900 tokens of invoice text, at 300 requests per second. Uncached prefill demand is $300\times6{,}300=1.89$ million tokens per second. With the static prefix matched, demand falls to $300\times900=270{,}000$ tokens per second, an 86% reduction. If one GPU prefills 60,000 tokens per second at target latency, prefill fleet need falls from about 32 GPUs to 5, before decode capacity is considered. Sensitivity is dominated by routing and salts: spreading requests randomly over 10 replicas means each replica must hold the 5,400-token prefix, which is cheap, but per-customer salts for 400 customers multiply retained prefixes to $400\times5{,}400=2.16$ million tokens of KV per replica if all are warm, likely exceeding the cache and causing eviction churn. Grouping salts by trust tier rather than by customer, where contracts allow, recovers most sharing. If examples are personalised per customer, matched length may drop to the 1,800-token schema alone, and prefill demand rises to $300\times4{,}500=1.35$ million tokens per second, most of the benefit gone.

Timing side channels deserve quantification rather than hand-waving. If a hit saves 90 ms of TTFT and network jitter has standard deviation 15 ms, an attacker probing repeatedly can distinguish hit from miss with a handful of samples, since averaging $k$ probes shrinks noise as $15/\sqrt{k}$ ms. Salts, not jitter, are the real defence where prefix existence is sensitive.

Other edges: LoRA adapters and multimodal inputs must enter the hash, or blocks computed under one adapter serve another. Model upgrades invalidate everything, so deploy-time cache warming determines whether the first minutes after release melt the prefill fleet. Eviction of blocks still referenced by running requests must wait for reference counts to fall, temporarily shrinking usable space.

Rules: if matched-token fraction is high and prefill is binding, then invest in prefix-aware routing and prompt restructuring before buying GPUs. If KV pressure causes preemptions while hit fraction is low, then shrink the retained cache or disable caching for that route. If tenants require isolation, then salt by the smallest trust domain that satisfies the requirement, and measure the hit cost of that choice explicitly. If a deploy changes the model or adapter set, then warm shared prefixes and watch TTFT separately for cold replicas. If hit fraction drops after a prompt edit, then diff the first tokens of the prompt before suspecting the engine.

Cache admission is a further refinement once hit economics are understood. Not every computed block deserves retention: unique suffix blocks from one-off documents evict shared prefixes and then never match again. Admitting blocks only after a second sighting, or protecting blocks with high historical match counts from eviction, biases retention toward proven reuse. If eviction rates rise while hit fraction falls, then admission policy, not cache size, is the first suspect. Measure matched tokens per evicted block to see whether retained space is earning its keep.

### Sources
- [vLLM automatic prefix caching design](https://docs.vllm.ai/en/v0.14.1/design/prefix_caching/)
- [SGLang: Efficient Execution of Structured Language Model Programs](https://arxiv.org/abs/2312.07104)

## Cheat sheet
- Reuse KV blocks for common prefixes via chained block hashes; prefill only the suffix.
- Static-first prompt structure and prefix-aware routing drive hit-token fraction.
- Salts isolate tenants; key cache by model/adapter identity.
- Monitor hit-token fraction, matched length, evictions; alert on decay.
- Cache memory trades against running-request capacity.

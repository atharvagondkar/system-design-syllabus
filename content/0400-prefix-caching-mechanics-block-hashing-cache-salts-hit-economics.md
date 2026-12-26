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

## Cheat sheet
- Reuse KV blocks for common prefixes via chained block hashes; prefill only the suffix.
- Static-first prompt structure and prefix-aware routing drive hit-token fraction.
- Salts isolate tenants; key cache by model/adapter identity.
- Monitor hit-token fraction, matched length, evictions; alert on decay.
- Cache memory trades against running-request capacity.

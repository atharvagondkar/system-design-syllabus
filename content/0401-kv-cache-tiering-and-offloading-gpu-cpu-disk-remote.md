---
title: KV-cache tiering and offloading: GPU → CPU → disk → remote
group: 17 · Latest AI systems design
order: 401
---
# KV-cache tiering and offloading: GPU → CPU → disk → remote

## Definition
KV-cache tiering stores attention key/value tensors across a memory hierarchy — GPU HBM, host CPU RAM, local NVMe, and remote/distributed stores — moving blocks between tiers based on reuse likelihood, instead of discarding them when GPU memory fills. Offloading is the movement mechanism; tiering is the policy. The goal is to preserve expensive prefill computation for prefixes, long contexts and multi-turn conversations that will be reused, at far lower cost per gigabyte than HBM.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| GPU KV cache       | --> | CPU / disk tier    | --> | remote KV store    |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- evict / reload ----+
```

## Intuition
GPU memory is the scarcest, most expensive tier, yet most cached KV is idle most of the time: a conversation paused while the user reads, a shared system prompt between bursts, a document queried intermittently. Tiering treats HBM as a cache of a cache — hot blocks on GPU, warm blocks in CPU RAM (tens of GB, PCIe/NVLink bandwidth), cold blocks on disk or remote storage (cheap, slower). Reuse then costs a transfer instead of a full re-prefill.

## How it works / Formal theory
Block management extends prefix caching: blocks have identity (chained hashes), location metadata, reference counts and eviction priority. When GPU blocks are needed, instead of dropping unreferenced blocks, the engine demotes them to CPU memory asynchronously; CPU tier evicts to disk/remote under its own policy. On a prefix match, blocks are promoted back — ideally overlapped with prefill of the unmatched suffix so transfer latency hides behind compute.

Transfer economics decide viability:

```
KV bytes per token = 2 (K and V) * layers * kv_heads * head_dim * bytes_per_elem
example: 80 layers, 8 KV heads, 128 dim, FP16 -> ~327KB/token
10k-token prefix ≈ 3.3GB; at 25GB/s effective PCIe ≈ 130ms to reload
re-prefill of 10k tokens on a large model: often 0.5-2s of GPU time
```

So CPU-tier reload can beat recompute by several times for long prefixes, while disk (a few GB/s) and remote (network-bound, plus serialisation) suit only very long or very expensive contexts, or cross-replica sharing where recompute is the alternative. GQA/MQA shrink KV per token (fewer KV heads), KV quantisation shrinks bytes further, both shifting the break-even toward recompute for short prefixes and toward tiering for capacity.

Policy design: admission (which blocks deserve demotion vs drop — shared prefixes and long contexts first), eviction (LRU with size/cost awareness; a block's value is recompute cost saved × reuse probability), promotion (fetch on match, prefetch predicted continuations), and coherence (model/adapter identity in keys; invalidation on version change). Systems in this space include vLLM's KV offloading connectors, LMCache-style layered caches, and Mooncake-style disaggregated KV stores; the architecture pattern matters more than the brand.

Operational concerns: host memory pinning and NUMA placement, transfer contention with model loading and tensor-parallel traffic, backpressure so demotion never stalls decode, and metrics per tier — hit rate, promotion latency, bytes moved, evictions by tier.

## Worked example
Hypothetical: a legal-document QA service has 40k-token shared matter files queried in bursts by different associates. GPU-only prefix cache holds ~30 matters; hit-token fraction 35%. Adding a CPU tier (512GB host RAM per node) holds ~150 matters; hit fraction rises to 71%, TTFT p95 for repeat matters falls from 6.5s to 1.4s (promotion overlapped with suffix prefill), and prefill GPU load drops enough to remove 3 of 12 GPUs. A disk tier was evaluated and rejected: reload of a 40k context (~13GB at FP16 KV for their model) from NVMe took ~2.5s, still better than 6.5s recompute, but burst patterns meant CPU tier already captured most reuse; disk added operational complexity for ~4 points of hit rate. KV quantisation to FP8 later halved transfer sizes and made the CPU tier effectively twice as large.

## Comparisons & trade-offs
| Tier | Capacity | Bandwidth | Reload vs recompute | Best for |
|---|---|---|---|---|
| GPU HBM | 10s of GB | TB/s | Instant | Hot prefixes, active requests |
| CPU RAM | 100s of GB | 10s of GB/s | Usually wins for long prefixes | Warm conversations, shared docs |
| Local NVMe | TBs | GB/s | Wins for very long contexts | Cold but valuable prefixes |
| Remote/distributed | Elastic | Network-bound | Wins vs recompute at scale | Cross-replica sharing, fleet cache |
| Recompute | Infinite | GPU compute | Baseline | Short prefixes, low reuse |

## Failure modes & traps
- Tiering short prefixes where transfer and bookkeeping cost more than recompute.
- Synchronous promotion stalling decode; transfers must overlap compute and respect priorities.
- Eviction policy blind to recompute cost, keeping cheap blocks and dropping expensive long-context blocks.
- Host memory pressure destabilising the node (OOM, swapping) because KV tier competes with everything else.
- Cross-tenant blocks in shared tiers without salt/isolation, widening the leak surface.
- Metrics only on GPU hit rate, hiding that CPU-tier hits are doing the work — or not.

## Interview follow-ups
**Q: When does offloading beat recompute?** A: When transfer time for the KV bytes is below prefill time saved — typically long prefixes, large models, fast interconnect; compute both sides with your KV bytes/token.
**Q: What gets demoted vs dropped?** A: Blocks with high recompute cost and reuse probability: shared prefixes, long contexts, active conversations; short unique suffixes are dropped.
**Q: How do GQA and KV quantisation change the design?** A: They shrink bytes/token, making tiers hold more and transfers faster, but also make recompute relatively cheaper for short prefixes.
**Q: Remote KV store risks?** A: Network contention, serialisation overhead, consistency/versioning, tenant isolation, and tail latency on promotion.
**Q: Metrics per tier?** A: Hit-token fraction, promotion latency, bytes moved, eviction counts, and TTFT split by hit tier.

## Cheat sheet
- Tier KV across HBM → CPU → disk → remote; demote instead of drop, promote on match.
- Break-even: transfer time vs prefill time saved; long prefixes favour tiering.
- KV bytes/token = 2 × layers × KV heads × head dim × element bytes.
- Policy: admission/eviction by recompute cost × reuse probability; overlap transfers with compute.
- Isolate tenants per tier; key by model identity; measure hits per tier.

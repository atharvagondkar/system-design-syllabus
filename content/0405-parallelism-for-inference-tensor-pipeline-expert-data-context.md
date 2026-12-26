---
title: Parallelism for inference: tensor, pipeline, expert, data, context
group: 17 · Latest AI systems design
order: 405
---
# Parallelism for inference: tensor, pipeline, expert, data, context

## Definition
Inference parallelism distributes a model and its workload across multiple GPUs. Tensor parallelism (TP) shards individual layers' matrices across GPUs that cooperate on every token. Pipeline parallelism (PP) assigns different layers to different GPUs, streaming requests through stages. Expert parallelism (EP) places mixture-of-experts (MoE) experts on different GPUs and routes tokens to them. Data parallelism (DP) replicates the whole model across replicas handling independent requests. Context/sequence parallelism shards long sequences or KV across GPUs.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| model shards       |     | tensor/pipeline/ex |     | collectives        |
|                    | --> | pert parallel      | --> |                    |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- throughput/latency ----+
```

## Intuition
Each strategy attacks a different constraint: TP attacks per-token latency and single-GPU memory, PP attacks memory with cheaper interconnect, EP attacks MoE capacity, DP attacks throughput, context parallelism attacks very long sequences. They compose — a large MoE deployment might run DP across nodes, TP within a node, EP across a rack — and each composition adds communication that must be hidden or paid for.

## How it works / Formal theory
Tensor parallelism: column-parallel then row-parallel linear layers with all-reduce communication per layer (typically two all-reduces per transformer block). Latency-critical and communication-heavy: needs NVLink-class bandwidth within a node; TP degree usually equals GPUs per node (2/4/8). Attention heads and KV are sharded across TP ranks, reducing per-GPU KV.

Pipeline parallelism: layers partitioned into stages; micro-batching fills pipeline bubbles. Communication is point-to-point activation transfers, far cheaper than all-reduce, so PP can span nodes on slower interconnect. Costs: pipeline bubble idle time, uneven stage memory/compute (embedding/LM head), and latency added per stage. For inference with continuous batching, bubbles are mitigated by many concurrent requests.

Expert parallelism: MoE routers send each token to top-k experts; EP places experts across GPUs with all-to-all communication. Challenges: load imbalance (popular experts hotspot), all-to-all latency at decode's small batch sizes, and combining EP with TP/DP layouts (attention DP + expert EP is a common pattern in large MoE serving, e.g. DeepSeek-style deployments). Capacity factors and token dropping policies trade quality for balance.

Data parallelism: independent replicas behind a router; near-linear throughput scaling, no communication, but each replica must hold the full model (or TP shard). Prefix-cache locality argues for smart routing over pure round-robin.

Context parallelism: sequence sharded across GPUs with ring-style attention communication; enables contexts whose KV exceeds one GPU, at communication cost per token. Related: KV sharding across TP ranks already helps; dedicated CP matters at extreme lengths.

```
choose by constraint:
 model doesn't fit / TPOT too high -> TP (within node)
 model huge, interconnect slow    -> PP across nodes
 MoE capacity                       -> EP + attention DP
 throughput                         -> DP replicas
 extreme context                    -> CP / KV sharding
communication per token: TP all-reduce >> EP all-to-all > PP point-to-point > DP none
```

## Worked example
Hypothetical: serving a 405B-class dense model. BF16 weights ~810GB; FP8 ~405GB. Single node 8x80GB=640GB: TP=8 with FP8 fits weights plus KV headroom, all-reduce over NVLink, TPOT acceptable for interactive use. Scaling throughput: DP replicas of the TP=8 group behind prefix-aware routing. A second deployment of a large MoE model (600B total, 40B active) uses attention data-parallel across 16 GPUs with expert parallelism across the same group: weights fit via EP sharding, but expert load imbalance at decode batch sizes requires capacity tuning and redundant experts for hot routes. Pipeline parallelism is chosen only for an offline batch-scoring job spanning two nodes on Ethernet, where latency is irrelevant and PP's cheap communication wins.

## Comparisons & trade-offs
| Strategy | Shards | Communication | Latency effect | Scales |
|---|---|---|---|---|
| Tensor (TP) | Layer matrices | All-reduce per layer | Reduces TPOT | Within node |
| Pipeline (PP) | Layers | Point-to-point | Adds stage latency | Across nodes |
| Expert (EP) | MoE experts | All-to-all | Router-dependent | Rack scale |
| Data (DP) | Requests | None | Neutral | Fleet |
| Context (CP) | Sequence/KV | Ring attention | Helps extreme length | Within/across node |

## Failure modes & traps
- TP across slow interconnect: all-reduce latency destroys TPOT gains.
- TP degree larger than needed, wasting GPUs that DP replicas would use better for throughput.
- PP stage imbalance and bubbles leaving GPUs idle.
- EP hotspots: a few experts saturate while others idle; no capacity/redundancy strategy.
- DP routing ignoring prefix-cache locality, halving effective capacity.
- Composing TP+PP+EP without measuring where communication time actually goes.

## Interview follow-ups
**Q: TP or PP for a model that does not fit one GPU?** A: TP within a node if NVLink available and latency matters; PP when spanning nodes or latency-tolerant. Often TP inside, PP/DP outside.
**Q: Why does TP need fast interconnect?** A: All-reduce per layer per token; latency and bandwidth directly add to TPOT.
**Q: MoE serving layout?** A: Attention DP + expert EP commonly; manage all-to-all cost and expert load imbalance with capacity factors/redundant experts.
**Q: Throughput scaling once model fits?** A: DP replicas with prefix-aware routing; TP only as large as memory/latency requires.
**Q: Extreme context serving?** A: KV sharding via TP, context parallelism, KV quantisation/tiering; watch per-token communication.

## Cheat sheet
- TP: shard layers, all-reduce, NVLink, latency+memory. PP: shard layer stack, cheap comms, bubbles.
- EP: shard MoE experts, all-to-all, imbalance risk. DP: replicas for throughput.
- CP: shard sequence/KV for extreme contexts.
- Compose deliberately; measure communication share of TPOT.
- Right-size TP; extra GPUs usually earn more as DP replicas.

---
title: SGLang RadixAttention vs vLLM PagedAttention; TensorRT-LLM, Dynamo, llm-d
group: 17 · Latest AI systems design
order: 408
---
# SGLang RadixAttention vs vLLM PagedAttention; TensorRT-LLM, Dynamo, llm-d

## Definition
This topic compares major LLM serving stacks. vLLM centres on PagedAttention: KV cache in paged blocks with hash-based prefix sharing. SGLang centres on RadixAttention: a radix tree (trie) over token sequences indexing cached KV, with reference counting and LRU eviction, plus a frontend language for structured generation programs. TensorRT-LLM is NVIDIA's optimised inference library with compiled engines and in-flight batching. NVIDIA Dynamo is a distributed serving framework layer (routing, disaggregation, KV-aware scheduling) above engines. llm-d is a Kubernetes-native distributed inference stack building on vLLM with gateway/scheduler components for disaggregated, KV-cache-aware serving.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| requests           |     | SGLang/vLLM/Tensor |     | GPU kernels        |
|                    | --> | RT-LLM             | --> |                    |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- Dynamo/llm-d routing ----+
```

## Intuition
All these systems solve the same physics — KV memory, batching, prefix reuse, scheduling — with different emphases: vLLM on general-purpose engine breadth, SGLang on prefix reuse and programmable generation, TensorRT-LLM on peak NVIDIA performance, Dynamo/llm-d on fleet-level orchestration above single-engine replicas. Choosing is workload- and operations-driven, not a benchmark beauty contest.

## How it works / Formal theory
PagedAttention (vLLM): fixed-size KV blocks, block tables per request, hash-chained block identity for prefix sharing, copy-on-write for forked sequences. Strengths: broad model/hardware support, mature OpenAI-compatible serving, large community, features from speculative decoding to disaggregation connectors.

RadixAttention (SGLang): cached prefixes form a radix tree keyed by token sequences; matching walks the tree to the longest cached prefix, nodes reference-counted, eviction LRU over leaves. This naturally handles branching reuse — many continuations of one prefix, few-shot variants, tree-of-thought, multi-turn branching — and SGLang's scheduler is cache-aware, ordering requests to maximise hits. Its frontend (fork/join, constrained generation) suits agentic/structured programs.

TensorRT-LLM: ahead-of-time compiled engines per model/GPU/parallelism configuration, highly optimised kernels, in-flight (continuous) batching, FP8/INT4 paths, disaggregated serving support. Trade-off: compilation step and NVIDIA-only, less flexible for rapid model churn.

Dynamo: datacenter-scale layer — KV-aware routing (send requests where prefix KV lives), disaggregated prefill/decode orchestration, autoscaling, KV cache management across tiers/nodes, engine-agnostic (vLLM, SGLang, TensorRT-LLM backends).

llm-d: Kubernetes-native approach — inference gateway with KV-cache-aware scheduling, disaggregated serving patterns, autoscaling on serving metrics, built around vLLM. Suits teams standardising on Kubernetes who need fleet-level intelligence beyond per-replica load balancing.

```
decision axes: prefix-reuse pattern | model churn | hardware | fleet orchestration | ops model
single replica engine choice != fleet architecture choice (Dynamo/llm-d sit above engines)
```

Evaluation method: benchmark on your workload shapes (prefix sharing pattern, length mix, concurrency, structured-output needs), measure TTFT/TPOT/tokens-per-GPU at SLO plus operational factors (upgrade cadence, model support lag, observability, failure behaviour).

## Worked example
Hypothetical: an agent platform with heavy shared prefixes (system+tools 3k tokens), branching subagent calls and structured outputs. Candidates benchmarked on replayed shapes: vLLM and SGLang within 5% on raw throughput; SGLang ahead on cache-hit-token fraction for branching workloads and structured-generation latency; vLLM ahead on model-support breadth for a planned model switch. Decision: SGLang for the agent tier, vLLM retained for general chat, both behind a KV-aware routing layer modelled on Dynamo/llm-d patterns (prefix-aware routing, per-pool autoscaling) rather than adopting a full framework immediately. TensorRT-LLM is reserved for a fixed-model, high-volume classification route where compilation cost amortises and peak efficiency matters most.

Migration between engines is eased by standardising the surrounding platform first: OpenAI-compatible API surface, OTel telemetry with common attributes, and workload benchmarks that any engine must pass. With those in place, engine choice becomes a per-tier optimisation rather than an architectural commitment, and teams can run bake-offs per release cycle. Without them, every engine switch is a rewrite of clients, dashboards and alerts, and the incumbent wins by inertia regardless of merit.

## Comparisons & trade-offs
| Stack | Centre of gravity | Prefix reuse | Ops profile |
|---|---|---|---|
| vLLM | General engine, breadth | Paged blocks, hash sharing | Easy start, fast model support |
| SGLang | Radix tree + program frontend | Tree matching, cache-aware scheduling | Strong for branching/structured |
| TensorRT-LLM | NVIDIA peak performance | Paged KV, compiled engines | Compile step, NVIDIA-only |
| Dynamo | Fleet orchestration | KV-aware routing, tiering | Datacenter-scale complexity |
| llm-d | Kubernetes-native fleet | KV-aware gateway scheduling | K8s-standardised teams |

## Failure modes & traps
- Choosing by headline benchmark on unlike workloads (no prefix sharing, uniform lengths).
- Confusing engine choice with fleet architecture; routing/autoscaling/disaggregation are separate layers.
- Underestimating model-support lag and upgrade cadence costs for compiled stacks.
- Radix/paged cache benefits assumed without prompt-structure and routing discipline.
- Adopting fleet frameworks before replica-level serving is measured and stable.

## Interview follow-ups
**Q: PagedAttention vs RadixAttention essence?** A: Paged blocks with hash-chained identity vs radix tree over token sequences; tree excels at branching prefix reuse with cache-aware scheduling.
**Q: When TensorRT-LLM?** A: Fixed model/hardware, high volume, peak efficiency worth compilation and NVIDIA lock-in.
**Q: What do Dynamo/llm-d add above engines?** A: KV-aware routing, disaggregation orchestration, autoscaling, fleet KV management.
**Q: How do you choose?** A: Benchmark production shapes at SLO, weigh model churn, hardware, ops model and ecosystem maturity.
**Q: Can you mix engines?** A: Yes — per-route tiers behind a common API/routing layer is common; standardise telemetry to compare.

## Deep dive — derivations, edge cases and decision rules

### Reuse geometry: blocks versus tree paths
Paged prefix sharing quantises reuse to block boundaries. With block size $b=16$ tokens and a shared prefix of $3{,}010$ tokens, only $\lfloor3010/16\rfloor\times16=3{,}008$ tokens are shareable if the tail block diverges, a negligible loss. The loss grows when many short prompts share $40$ tokens: two full blocks are reused and eight tokens recomputed, so reuse efficiency is $80\%$ of the common part. A radix tree can match token-level paths more finely, but pays pointer chasing, node metadata, and eviction bookkeeping. Neither structure creates reuse; both only exploit prompt structure that routing preserves.

$$
\text{saved prefill}= \lambda \cdot h \cdot L_{shared},\qquad
\text{effective hit}=h\cdot\frac{\lfloor L_{shared}/b\rfloor b}{L_{shared}}
$$

Here $\lambda$ is request rate, $h$ is the fraction arriving where the prefix resides, and $L_{shared}$ is shared length. This exposes a fleet truth: doubling cache size cannot compensate for routing that sends follow-ups to replicas lacking the prefix. KV-aware routing raises $h$; larger caches raise retention time. They are substitutes only within limits.

### A second example: code-review fleet
Hypothetical: $18$ requests/s review pull requests. Each prompt contains a $5{,}200$-token repository guide, a $900$-token diff, and branches into three checks sharing the guide plus diff. Without reuse, prefill demand is $18\times3\times6{,}100=329{,}400$ tokens/s. If the first check populates cache and siblings hit $6{,}100$ tokens with probability $0.85$, expected prefill per trio is $6{,}100+2(0.15\times6{,}100)$ plus output-side work ignored, about $7{,}930$ tokens, a $57\%$ reduction from $18{,}300$. Sensitivity: if repository guides are personalised per team so shared length falls to $700$ tokens, expected saving shrinks below $12\%$, and engine choice should pivot to decode kernels and model support. If concurrency rises and cache evicts between sibling checks, hit probability drops from $0.85$ to $0.4$; prefill per trio rises to $13{,}420$ tokens, erasing most benefit despite identical software. Scheduling siblings together can matter more than switching engines.

TensorRT-LLM-style compilation changes the cost equation when model and shapes are stable: a $45$-minute engine build amortised over $30$ days is irrelevant, but weekly model churn across eight GPU types creates $24$ artefacts to validate. Dynamo or llm-d style routing adds control-plane complexity whose payoff appears only when multiple replicas, pools, or disaggregation stages exist.

### Failure corners
Radix trees can retain many near-duplicate branches and evict broadly useful roots under leaf-LRU pressure. Hash-based block sharing must include adapter, LoRA, and multimodal embedding identity or reuse becomes cross-tenant contamination. Compiled engines may silently fall back for unsupported shapes, turning benchmarked paths into slow paths. Fleet routers can hotspot replicas holding popular prefixes, improving cache hits while destroying queueing delay.

### Decision rules
If shared-prefix tokens exceed $30\%$ of prefill and branching is common, then benchmark radix-style reuse and cache-aware scheduling first. If model churn is weekly or hardware is heterogeneous, then favour the engine with fastest model support over peak kernel gains under $10\%$. If one replica serves the workload, then skip fleet orchestration layers. If prefix hit rate is high but queue delay rises, then cap routing affinity and replicate hot prefixes. If a route is fixed-model and exceeds $60\%$ fleet GPU hours, then evaluate compiled engines for that route alone.

Benchmark design decides whether comparisons mean anything. Replay production-like prompt structures, including system text, tool definitions, branching, and length mix, and report hit-token fraction beside TTFT and TPOT. A benchmark with unique random prompts measures only cold prefill and will systematically undervalue cache-aware systems. Conversely, a benchmark repeating one prompt measures cache lookup, not serving. Include failure drills: replica loss during long generations, cache eviction under burst, and model-version rollout. Operational maturity shows in metrics quality, upgrade cadence, and how quickly a bad engine version can be rolled back per route without client changes. Those factors routinely outweigh a $3\%$ kernel advantage.

### Sources
- [Efficient Memory Management for Large Language Model Serving with PagedAttention](https://arxiv.org/abs/2309.06180)
- [SGLang: Efficient Execution of Structured Language Model Programs](https://arxiv.org/abs/2312.07104)

## Cheat sheet
- vLLM: paged KV blocks, breadth. SGLang: radix-tree prefix cache, branching/structured strength.
- TensorRT-LLM: compiled NVIDIA peak performance, less flexibility.
- Dynamo/llm-d: fleet layer — KV-aware routing, disaggregation, autoscaling.
- Benchmark your prefix/length/concurrency shapes at SLO; ops factors decide ties.

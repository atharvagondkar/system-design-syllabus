---
title: 'Design the end-to-end AI latency and cost budget: composing retrieval, caching, routing and serving levers under one p95 SLO'
group: 15 · AI/ML system design
order: 538
---
# Design the end-to-end AI latency and cost budget: composing retrieval, caching, routing and serving levers under one p95 SLO

> AI system design · latency, cost and quality as one budget

## Definition

An **end-to-end AI latency and cost budget** is a single accounting frame that
assigns every stage of an AI request — queueing, query embedding, hybrid
retrieval, reranking, context compression, routing, prompt/KV-cache reuse,
prefill, decode, and the autoscaling capacity underneath — a share of one
latency SLO (usually p95 time to first token, TTFT, plus a completion or
time-per-output-token, TPOT, target) and a share of one cost target (cost per
successful task), subject to a quality floor. The individual levers are taught
elsewhere in this syllabus and are linked, not re-taught, here:
[LLM inference serving architecture](0287-llm-inference-serving-architecture.html),
[continuous batching](0288-continuous-batching-and-iteration-level-scheduling.html),
[KV cache and PagedAttention](0289-kv-cache-management-and-pagedattention.html),
[speculative decoding](0291-speculative-decoding-and-draft-models.html),
[quantisation](0292-quantisation-and-model-compression-serving-trade-offs.html),
[model routing and cascading](0294-model-routing-and-cascading-small-to-large.html),
[prompt and semantic caching](0297-prompt-caching-and-semantic-caching.html),
[embedding pipeline design](0301-embedding-pipeline-design-and-re-embedding-migrations.html),
[hybrid retrieval](0366-hybrid-retrieval-bm25-dense-sparse-splade-colbert-late-interaction.html),
[reranking and context compression](0369-reranking-and-context-compression-after-retrieval.html),
and [GPU fleet autoscaling](0409-gpu-fleet-autoscaling-and-capacity-maths-for-ai-apis.html).
This page is the composition skill: no lever is free, several levers spend the
same underlying resource, and the interview-grade answer names the regime —
batch size, context length, repeat rate, traffic shape, SLO — before naming
techniques. Listing all twelve levers unconditionally is the listicle answer;
budgeting them against each other is the system-design answer.

> Provenance note: this page was prompted by a LinkedIn list of twelve AI
> system-design interview topics (KV cache, semantic cache, continuous
> batching, speculative decoding, model routing, hybrid retrieval, reranking,
> context compression, embedding generation, quantisation, prompt caching,
> inference autoscaling) by Rohit Jain. The author's claim to have taught
> system design to 30k people is an author claim, unverified, and the post
> carried a sweetcodey promotion; the list is used as topic framing only and
> every mechanism below is grounded in the primary sources at the end.

## Intuition

Think of the request as a relay where each runner can also change the length
of the next runner's leg. Reranking deeper improves which chunks enter the
context, but spends milliseconds now and can shrink the context (fewer, better
chunks), saving prefill later. Context compression cuts prefill tokens but
adds its own latency, risks deleting the one number the answer needed, and —
if it compresses differently each time — destroys prompt-cache prefix hits.
Semantic cache short-circuits the whole relay, at a false-hit risk that no
other lever has. Routing changes every term at once: a smaller model prefills
and decodes faster and cheaper, with a different KV-cache footprint, a
different prompt cache, and a quality delta concentrated in whichever slice
the router misjudges. Continuous batching and speculative decoding fight over
the same spare compute: batching spends it on other users' throughput,
speculation spends it on this user's latency, and which one wins depends on
how full the GPU already is. Autoscaling lag never appears as "GPU
utilisation" in the budget; it appears as queue wait at the front. A budget
makes these trades explicit and arithmetic instead of vibes.

## How it works / Formal framework

**1. Write the budget as equations, with the short-circuit first.**

Let $h_s$ be the semantic-cache hit rate, $\tau$ its similarity threshold, and
$f(\tau)$ the false-hit rate among hits. Only the $1-h_s$ fraction pays the
full chain:

$$ \mathrm{TTFT} = T_{\text{queue}} + T_{\text{embed}} + T_{\text{hybrid}} + T_{\text{rerank}} + T_{\text{compress}} + T_{\text{prefill, net}} + T_{\text{orch}} $$

$$ T_{\text{prefill, net}} \approx (1 - h_p)\, T_{\text{prefill}}(\text{context tokens}) $$

where $h_p$ is the prompt-cache hit fraction of the prefix. Completion time
adds decode: $T_{\text{total}} \approx \mathrm{TTFT} + N_{\text{out}} \times
\mathrm{TPOT}$, with TPOT set by batch occupancy, KV-cache reads, quantisation
and speculative acceptance. Cost per successful task divides everything —
including failed, retried and falsely-cached answers — by successes, not by
requests:

$$ C_{\text{task}} = \frac{C_{\text{embed}} + C_{\text{retrieve}} + C_{\text{rerank}} + C_{\text{compress}} + C_{\text{input}}(1-h_p^{\text{eff}}) + C_{\text{output}} + C_{\text{capacity idle}}}{P(\text{success})} $$

**2. Percentiles do not add.** The p95 of a sum is not the sum of stage p95s.
If stage tails are independent, summing p95s is conservative (the joint tail is
thinner than the sum suggests, roughly a convolution, not an addition). If
tails are correlated — one overloaded GPU pool inflates queue, prefill and
TPOT together; one sick vector shard inflates hybrid and rerank together —
summing p95s can still understate the incident tail. The defensible method:
allocate stage budgets from measured stage distributions, then validate the
composed p95 on real traces (or a load test at target concurrency), and keep
explicit headroom for correlation. Never present "stage p95s sum to the SLO"
as proof; present it as an allocation to be verified end-to-end. The same
applies to the semantic-cache mixture: overall p95 is a mixture of a fast hit
path and a slow miss path, so a 15% hit rate barely moves p95 TTFT (the 95th
percentile still lives in the miss path) while moving mean cost a lot. Hit
rate is primarily a cost lever; it only becomes a tail-latency lever when
$h_s$ approaches the percentile you care about.

**3. Prefill is compute-bound; decode is memory-bandwidth-bound.** That one
fact sorts the levers. Prefill-side savings: prompt caching (skip exact-prefix
prefill), compression (fewer tokens), reranking to fewer chunks, routing to a
smaller model, chunked prefill (protects other requests' decode from your
prefill). Decode-side savings: KV-cache size management (GQA shapes, FP8 KV,
PagedAttention so concurrency fits), quantisation (fewer weight bytes read per
token), speculative decoding at low batch (draft proposes, target verifies in
parallel, output distribution exactly preserved under rejection sampling),
continuous batching at high batch (throughput up, per-user TPOT worse — it is
a dial, not a free win). Embedding generation sits offline: it decides index
freshness and re-embedding migration cost, while only the single query
embedding is on the request path.

**4. The three caches are three different budget lines.** KV cache: within a
request/engine, exact tensors, trades GPU memory for decode compute; sized by
$2 \times \text{layers} \times \text{KV heads} \times d_{\text{head}} \times
\text{tokens} \times \text{sequences} \times \text{bytes}$. Prompt cache:
across requests, exact prefix only, saves prefill cost and TTFT, cannot change
the answer; one changed early token (timestamp, user name, reordered tools)
invalidates the rest, so prompts are designed stable-first, volatile-last, and
cache writes can cost more than plain input below a break-even reuse rate.
Semantic cache: across requests, similar question, returns a stored answer
without calling the model, and is the only one that can be *wrong* — it needs
a false-hit budget $f(\tau)$ tuned on labelled pairs from your own logs, TTL,
scope keys (tenant, user, locale, model and corpus version), and never-cache
classes for personalised, time-sensitive or permission-scoped intents.
Confusing these three is the most common follow-up failure on this topic list.

**5. Capacity is a queueing term, not a utilisation term.** By Little's law,
$L = \lambda W$: at arrival rate $\lambda$, the concurrency you must hold is
set by time in system $W$, which the budget itself determines — slower decode
means more concurrent sequences means more KV cache means lower admissible
batch. Autoscaling signals should be queue depth, running sequences, KV-cache
occupancy and TTFT/TPOT SLO burn, not CPU or raw GPU utilisation (which
saturates early under continuous batching and cannot distinguish medium load
from overload). Cold start — node provisioning, image pull, weight load,
warm-up — takes minutes, so interactive tiers keep warm minimum replicas,
scale up fast and down slowly, and answer spikes shorter than cold start with
headroom, admission control, load shedding and graceful degradation (route to
the smaller model, shrink rerank depth, cap output) rather than with replicas
that arrive after the spike.

## Diagram

```text
Request --> Semantic cache? --hit (false-hit budget)--> Stored answer
                | miss
                v
Queue wait --> Query embed --> Hybrid retrieve (BM25 + dense, RRF)
                --> Rerank (depth = latency dial) --> Compress? (quality risk)
                --> Router (small vs large model: moves every term)
                --> Prompt cache hit? --yes--> Prefill only the suffix
                | no
                v
           Prefill (compute-bound) --> Decode (bandwidth-bound)
           KV cache pool + continuous batching + quantisation
           + speculative decoding (low batch) --> Streamed answer
Underneath: autoscaling on queue depth / KV occupancy / TTFT burn,
warm replicas, admission control and a degradation ladder for spikes
```

## Worked example

Hypothetical numbers, labelled as such; the method is the point. A support
assistant has p95 TTFT SLO 1,200 ms, p95 completion SLO 6 s at up to 300
output tokens, and a cost target per successful task. Measured stage
distributions at target concurrency (illustrative): queue p50/p95 20/180 ms,
query embed 15/35, hybrid retrieval 40/90, rerank of 50 candidates 60/140,
compression 25/60, prefill net of a 60% prompt-cache prefix hit 180/420,
orchestration/network 30/70. The naive p95 sum is 995 ms — inside the SLO with
~200 ms headroom, but that sum is an allocation, not a measurement: trace p95
must confirm it, and the correlated-failure case (queue and prefill inflating
together on a hot replica) is what the headroom is for. Decode: at TPOT p95
18 ms, 300 tokens add 5.4 s, so completion p95 ≈ 6.4 s — over SLO even though
TTFT passes. The budget forces a choice: cap output at 250 tokens (4.5 s),
enable speculative decoding on the latency tier (acceptance permitting, TPOT
toward ~12 ms → 3.6 s), route short-answer intents to the small model, or
renegotiate the completion SLO because streaming makes TTFT the felt metric.
Each option is priced in the same frame instead of argued separately.

Cost waterfall per 1,000 requests (hypothetical prices: input USD 2/M tokens,
output USD 8/M; 4,000 input and 400 output tokens; retrieval + rerank + query
embedding USD 0.55/1k). Baseline LLM cost is USD 8.00 input + 3.20 output =
11.20, total 11.75/1k. Apply levers sequentially, in path order, so savings
are not double-counted: semantic cache at 15% hit rate (false-hit rate inside
its budget, lookup USD 0.10/1k) leaves 85% paying the chain → input 6.80,
output 2.72. Routing 65% of the remainder to a small model at one-fifth price
(multiplier $0.65 \times 0.2 + 0.35 = 0.48$) → input 3.26, output 1.31.
Prompt caching 60% of input prefix at one-tenth read price (input multiplier
$0.4 + 0.6 \times 0.1 = 0.46$) → input 1.50. Total ≈ 1.50 + 1.31 + 0.55 +
0.10 = **USD 3.46/1k, ~71% below baseline** — conditional on three quality
gates the waterfall cannot show: false-hit rate at threshold $\tau$, routed-
slice quality vs the large model, and answer quality with the cached prefix
design. Report the waterfall with those gates, or do not report it.

Interaction check before committing: compression was left *out* of the
waterfall deliberately — in this design it would cut input tokens further but
breaks the stable prefix the prompt cache depends on and adds 25–60 ms; the
budget says prompt caching wins here, compression is reserved for the
long-document tier where prefixes are not shared. That is the kind of
either/or the frame exists to settle.

## Failure modes

- **Summing stage p95s and calling it the SLO:** conservative under
  independence, wrong under correlation, and never a substitute for trace or
  load-test p95 at target concurrency.
- **Semantic cache sold as a latency lever at 15% hit rate:** p95 still lives
  in the miss path; and without a false-hit budget, TTL and scope keys it
  serves stale, cross-tenant or personalised answers confidently.
- **Compression plus prompt caching in the same path, unordered:** per-request
  compression destroys prefix hits; you pay the compressor and lose the cache.
- **Speculative decoding left on at saturation:** verification compute
  competes with real batch work; acceptance collapse on a shifted traffic mix
  turns a staging win into a production p95 regression. Gate it by batch
  occupancy and measured acceptance per slice.
- **Continuous batching tuned for throughput on a latency tier:** max
  sequences raised until TPOT breaches SLO for everyone; the dial was set by
  the wrong objective.
- **Rerank depth as a quality-only knob:** cross-encoder cost scales with
  candidates × length; depth 200 vs 50 is a latency decision, and reranking
  cannot recover documents hybrid retrieval never returned.
- **Autoscaling on CPU/GPU utilisation:** pods scale after the queue has
  already eaten the SLO; cold starts land after the spike. Scale on queue
  depth, KV occupancy and SLO burn, with warm floors.
- **Routing savings quoted from a paper:** RouteLLM-style results (e.g. large
  cost cuts at ~95% of strong-model quality on specific benchmarks and model
  pairs) are not constants; calibrate the threshold on your traffic, monitor
  per-slice quality, and remember router errors are asymmetric — hard query
  to weak model is a visible failure, easy query to strong model is only
  money.
- **Quantisation validated on perplexity only:** INT4 degradation concentrates
  in reasoning, maths, code and long context; gate on task evals per slice,
  and remember 4× smaller weights is not 4× faster at large batch.
- **Double-counted waterfall:** applying each lever's percentage saving to the
  original baseline instead of sequentially in path order.

## Decision table

| Regime / signal | Budget call | Why |
|---|---|---|
| Repeat-heavy, cacheable intents, measured repeat rate high | Semantic cache with tuned $\tau$, TTL, scope keys | Cost short-circuit; false-hit budget is the design |
| Long stable system prompt / shared documents | Prompt caching, stable-first prompt design | Exact-prefix prefill saving, zero answer change |
| Low concurrency, latency tier | Speculative decoding on, batch cap low | Spare compute buys this user's TPOT |
| High concurrency, throughput tier | Continuous batching up, speculation off/shrunk | Spare compute belongs to other users |
| Identifier-heavy + paraphrase query mix | Hybrid BM25 + dense with RRF, then rerank | Opposite failure classes; recall caps rerank |
| Context cost dominated by retrieved chunks | Rerank to fewer chunks before compressing | Cheaper, citable, preserves prefix design |
| Unshared long documents, no prefix reuse | Context compression with entity/number guardrails | Prefill saving where cache cannot help |
| Clear difficulty split in traffic | Router with calibrated threshold + slice monitoring | One lever moves latency, cost and quality together |
| Memory-bound decode, quality headroom proven | INT4/FP8 quantisation + FP8 KV | Fewer bytes read per token; eval-gated |
| Spiky traffic, cold start in minutes | Warm floor, queue/KV-based scaling, degradation ladder | Replicas cannot answer spikes shorter than cold start |

**Degradation ladder (cross-half, in order):** shrink rerank depth → cap
output tokens → route borderline slice to small model → disable compression
(it costs latency) → serve semantic-cache hits at a temporarily stricter
$\tau$ only for pre-approved intents → queue with honest wait UX → shed
lowest-priority tier. Each rung states its quality price in advance; improvising
the ladder during an incident is how quality dies silently.

**What to measure per term:** queue wait and admission rejects; embed latency;
hybrid Recall@k by query class; rerank latency vs depth and nDCG gain;
compression ratio vs answer-quality delta; router slice quality and
escalation rate; prompt-cache hit rate from usage fields; prefill tokens/sec;
TPOT vs batch occupancy; speculative acceptance $\alpha$ per slice; KV-cache
occupancy and preemptions; semantic hit and false-hit rates; autoscaling lag
from signal to warm replica; cost per successful task by tier.

## Deployment — AWS / GCP / Azure

Nearest equivalents by budget term, not clones; names, quotas, GPU shapes and
cache pricing/TTL terms change by model generation — verify current official
docs before committing numbers.

| Budget term | AWS | GCP | Azure |
|---|---|---|---|
| Managed model + prompt cache | Amazon Bedrock (prompt caching, provisioned throughput) | Gemini Enterprise Agent Platform models (context caching) | Microsoft Foundry models (prompt caching) |
| Self-hosted serving (batching, KV, speculation) | SageMaker AI endpoints / EKS + vLLM on GPU node pools | GKE + vLLM / TPU serving, custom endpoints | AKS + vLLM, Azure ML endpoints |
| Hybrid retrieval + rerank | OpenSearch (BM25 + vector) + Bedrock Knowledge Bases / rerank models | Vertex AI Search / AlloyDB pgvector + ranking API | Azure AI Search (hybrid + semantic ranker) |
| Semantic cache / gateway | ElastiCache + API gateway / Bedrock Guardrails at the edge | Memorystore + Apigee / gateway policy | Azure Cache for Redis + APIM |
| Autoscaling signals | EKS + KEDA on queue/KV metrics, Karpenter GPU nodes | GKE HPA/KEDA + node auto-provisioning | AKS KEDA + cluster autoscaler |
| Observability for the budget | CloudWatch + X-Ray traces per stage | Cloud Monitoring + Cloud Trace | Azure Monitor + Application Insights |

The budget itself is cloud-independent: the same equations, percentile method
and degradation ladder apply; only the meter prices, cache terms and cold-start
profile change. Managed APIs convert capacity risk into per-token price and
rate limits (queue wait becomes provider throttling); self-hosting converts it
into warm-replica idle cost and autoscaling lag. Price both in cost per
successful task at your traffic shape, not in headline token price.

## Interview follow-ups

**Q: Your stage p95s sum to less than the SLO. Are you done?** A: No — p95s do
not add. Independence makes the sum conservative, correlation makes it
optimistic; validate composed p95 on traces/load test and keep headroom.

**Q: Semantic cache vs prompt cache vs KV cache?** A: Stored answer for a
similar question (can be wrong), exact-prefix prefill reuse (answer
unchanged), and in-engine tensors for decode (memory for compute). Different
terms, different risks.

**Q: Batching or speculative decoding?** A: Depends on occupancy. Saturated
GPU: batching. Idle capacity on a latency tier: speculation, gated by
measured acceptance; they spend the same spare compute.

**Q: Where does autoscaling show up in the budget?** A: As queue wait and
admission rejects, driven by cold-start lag — hence warm floors, queue/KV
signals and a degradation ladder for sub-cold-start spikes.

**Q: Compression and prompt caching both cut input cost — use both?** A: Only
with ordering that preserves a stable prefix; per-request compression usually
destroys cache hits, so choose per tier and prove it with the waterfall.

**Q: How do you quote the saving?** A: Sequential waterfall in path order,
divided by successful tasks, with the quality gates (false-hit rate, routed
slice, quantisation evals) stated next to the number.

## Cheat sheet

- One frame: TTFT = queue + embed + hybrid + rerank + compress + prefill net
  of cache; total adds $N_{\text{out}} \times$ TPOT; cost divides by successes.
- p95s do not add; validate on traces, keep correlation headroom.
- Prefill compute-bound (cache/compress/route), decode bandwidth-bound
  (KV/quantise/speculate at low batch, batch at high batch).
- Three caches, three risks; only semantic cache can answer wrongly.
- Routing moves every term; calibrate on your traffic, monitor slices.
- Autoscaling lag is queue wait; scale on queue/KV/SLO burn, warm floors,
  degradation ladder priced in advance.
- Waterfall savings sequentially, never double-counted, always with quality
  gates.

## Primary sources

- PagedAttention / vLLM (Kwon et al., SOSP 2023): https://arxiv.org/abs/2309.06180
- Orca, iteration-level scheduling (Yu et al., OSDI 2022): https://aiichironakano.github.io/cs653/Yu-Orca-OSDI22.pdf
- Speculative decoding (Leviathan et al., ICML 2023): https://arxiv.org/abs/2211.17192
- Speculative sampling (Chen et al., 2023): https://arxiv.org/abs/2302.01318
- RouteLLM (Ong et al., 2024): https://arxiv.org/abs/2406.18665
- Reciprocal Rank Fusion (Cormack et al., SIGIR 2009), via summary: https://theplainpaper.com/concepts/reciprocal-rank-fusion-rrf-304
- ColBERT late interaction (Khattab & Zaharia, SIGIR 2020): https://arxiv.org/abs/2004.12832
- LLMLingua prompt compression (Jiang et al., EMNLP 2023): https://arxiv.org/abs/2310.05736
- GPTCache semantic caching (Bang, NLP-OSS 2023), via summary: https://agentsfordevs.com/guides/semantic-caching
- GPTQ (Frantar et al., ICLR 2023): https://arxiv.org/abs/2210.17323
- AWQ (Lin et al., MLSys 2024): https://arxiv.org/abs/2306.00978
- Matryoshka Representation Learning (Kusupati et al., NeurIPS 2022): https://arxiv.org/abs/2205.13147
- Seed list that triggered this sweep (Rohit Jain; taught-SD-to-30k is an author claim, unverified; sweetcodey promotion in the original — framing only, nothing copied): https://lnkd.in/p/dAF8E2-j

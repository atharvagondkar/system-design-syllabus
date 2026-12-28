---
title: Token, cost and latency telemetry: TTFT, TPOT, cost per task
group: 17 · Latest AI systems design
order: 392
---
# Token, cost and latency telemetry: TTFT, TPOT, cost per task

## Definition
Token, cost and latency telemetry is the measurement layer for AI serving economics and responsiveness. TTFT (time to first token) is latency from request arrival to first generated token, dominated by queueing and prefill. TPOT (time per output token, also inter-token latency) is decode speed once generation starts. Cost per task is total spend — model tokens, tools, retrieval, retries, judge grading — divided by completed tasks, the unit that connects engineering to unit economics.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| model calls        |     | TTFT/TPOT/token    |     | cost per task      |
|                    | --> | telemetry          | --> |                    |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- alerts ----+
```

## Intuition
Users feel TTFT (is it alive?) and TPOT (is it flowing?); finance feels cost per task; capacity planning feels tokens per second per GPU. Averages lie for all three: distributions, percentiles and segmentation by model, feature, tenant and context length are where the truth lives. A cheap model that retries three times is not cheap.

## How it works / Formal theory
Latency decomposition for a streaming request:

```
TTFT = queue_wait + prefill_time(input_tokens, cache_hit) + network
total_latency ≈ TTFT + TPOT * output_tokens
goodput = requests meeting latency SLO / total requests
```

Prefill is compute-bound and grows with input length; decode is memory-bandwidth-bound and roughly constant per token at fixed batch size, rising as batch grows. Report p50/p95/p99 for TTFT and TPOT separately, segmented by input-length bucket — a single p95 mixes 200-token and 100k-token requests into nonsense.

Token accounting must distinguish input, output, cached-input (often discounted), reasoning tokens (billed as output on many providers), and tokens spent on failed/retried attempts. Cost per task:

```
cost_per_task = Σ_attempts (tok_in*p_in + tok_cached*p_cached + tok_out*p_out)
              + tool/retrieval/judge costs
              all divided by successful tasks (and also report per attempted task)
```

Cost per successful task is the honest denominator: it penalises unreliability. Track cost per task by feature/model/prompt version to catch regressions from prompt bloat (input tokens creeping up release over release) and retry storms. Alerting: burn-rate alerts on cost per task and TTFT p95 by segment, not raw spend, which legitimately grows with traffic.

Capacity link: required decode throughput = peak concurrent streams × target TPOT rate; prefill throughput from input token rate. These convert telemetry into GPU fleet sizing.

## Worked example
Hypothetical: a summarisation feature shows p95 total latency 11s, but decomposition does not reconcile: TTFT p95 is 4.2s (queue wait 2.8s at peak, prefill 1.4s for median 9k input tokens) and TPOT is 38ms with median output 420 tokens, implying decode alone of roughly 16s for a median request. Segmentation resolves the contradiction — two populations are blended: short docs (2k in, 150 out, total ~3s) and long docs (30k in, 900 out, total ~28s). The blended percentiles hid both. Fixes: route long docs to a model/pool with chunked prefill and higher concurrency, cap output length by doc class, and set separate SLOs per class. Cost analysis: cost per successful summary $0.041, of which retries after timeouts add 18%; raising the client timeout for the long-doc class cuts retry cost and improves success rate simultaneously.

Instrumentation points must be defined precisely or numbers cannot be compared across providers and engines: TTFT measured from request acceptance at the gateway or from engine admission differ by queueing treatment, and TPOT should exclude the first token and any tool-call pauses in agentic flows. Token counts should come from engine/provider usage fields, not client-side estimation, and cost tables must be versioned so historical cost-per-task can be recomputed when prices change. Publish these definitions alongside dashboards; most telemetry arguments are definition mismatches, not data errors.

## Comparisons & trade-offs
| Metric | User meaning | Main driver | Watch out |
|---|---|---|---|
| TTFT | Responsiveness | Queueing + prefill | Input-length mix |
| TPOT | Streaming fluency | Batch size, decode speed | Batching trades TPOT for throughput |
| Total latency | Task completion time | TTFT + TPOT×output | Output-length variance |
| Cost/request | API spend | Tokens × price | Ignores retries/failures |
| Cost/successful task | Unit economics | All spend ÷ successes | Needs outcome labelling |
| Tokens/task | Efficiency | Prompt + reasoning + retries | Prompt bloat creep |

## Failure modes & traps
- Reporting mean latency; tail behaviour is what users complain about.
- Blending segments with 10x different input lengths into one percentile.
- Counting only successful-request tokens, hiding retry and failure spend.
- Ignoring cached-token and reasoning-token billing rules when forecasting cost.
- Optimising TPOT with tiny batches and destroying throughput/cost, or the reverse.
- Cost dashboards without prompt/model version attribution, so regressions cannot be assigned to a change.

## Interview follow-ups
**Q: TTFT p95 spiked, TPOT flat — diagnosis?** A: Queueing or prefill: check concurrency vs capacity, input-length shift, prefix-cache hit rate, and admission control.
**Q: How do you define cost per task for an agent?** A: All model/tool/retrieval/judge spend across attempts and subagents, divided by successful tasks; also report per attempt and by version.
**Q: Latency SLO design?** A: Per segment (feature × length class), TTFT and total separately, percentile-based with goodput reporting.
**Q: Batching trade-off?** A: Larger batches raise throughput and lower cost/token but worsen TPOT and TTFT; tune to SLO, consider chunked prefill and priority queues.
**Q: Prompt got longer, quality up slightly, cost up 30%?** A: Cost-per-successful-task by prompt version decides; try caching, trimming, or routing easy cases to a smaller model.

## Deep dive — derivations, edge cases and decision rules

### From percentiles to fleet size

TTFT and TPOT become capacity numbers through concurrency, not through averages. Little's law, $L=\lambda W$, links arrival rate $\lambda$, mean time in system $W$ and mean concurrent requests $L$. For a streaming workload, decode concurrency is approximately arrival rate multiplied by decode duration, while prefill load is arrival rate multiplied by uncached input tokens. Those are different resources, so one fleet figure derived from requests per second hides which phase saturates first:

$$
L_{\text{decode}}\approx\lambda\,\text{TPOT}\,E[n_{\text{out}}],\qquad
R_{\text{prefill}}\approx\lambda\,E[n_{\text{in}}(1-h)],
$$

with $h$ the cached-prefix token fraction. Percentiles need similar care: p95 total latency is not p95 TTFT plus p95 TPOT times p95 output length, because the request suffering slow queueing is rarely the same request generating the longest answer. Compute total latency per request first, then take percentiles of that joined distribution.

Take a hypothetical live language-tutoring service at 240 new turns per second during an evening peak. Mean input is 3,200 tokens with 75% served from prefix cache, mean output is 260 tokens, TTFT averages 0.55 s and TPOT averages 24 ms. Decode lasts about 6.24 s, so $L_{\text{decode}}\approx240\times6.24\approx1{,}498$ concurrent streams. Prefill demand is $240\times800=192{,}000$ uncached tokens per second. If one GPU sustains 55,000 prefill tokens per second at the latency target and 420 concurrent decode streams at 24 ms TPOT, prefill implies 3.5 GPUs while decode implies 3.6 GPUs, a balanced fleet of roughly five after headroom. Sensitivity changes the answer quickly: if cache hit fraction falls from 0.75 to 0.50, prefill demand doubles to 384,000 tokens per second and prefill alone needs about seven GPUs. If learners instead elicit 520-token answers, decode concurrency doubles while prefill is unchanged. A dashboard showing only requests per second would call both events identical traffic growth.

Cost needs the same decomposition. Suppose input costs USD 0.40 per million uncached tokens, cached input USD 0.04, output USD 1.60, and speech synthesis adds USD 0.0011 per turn. Expected model cost per attempted turn is $800(0.40)+2{,}400(0.04)+260(1.60)$ micro-USD, i.e. USD 0.000832, plus synthesis gives USD 0.001932. With a 94% successful-turn rate, cost per successful turn is about USD 0.00206. If a prompt change raises uncached input by 500 tokens but lifts success to 96%, unit cost becomes roughly USD 0.00222, so the apparently better prompt is worse economically unless retention value covers the gap.

Failure modes cluster around definitions. TTFT measured at gateway arrival includes queueing; measured at engine admission it excludes the very delay users feel. TPOT computed over an agent turn that pauses for tools mixes model speed with external APIs. Tokeniser estimates drift from billed usage, especially for multilingual text and tool schemas. Client disconnects can leave generated tokens billable but invisible to success denominators.

Use explicit rules. If TTFT p95 rises while TPOT and output length stay flat, then investigate queueing, prefill load and cache hits before buying decode capacity. If TPOT rises with batch size, then admission limits or more decode replicas are the lever. If cost per attempt falls but cost per successful task rises, then reliability, not token price, is the regression. If a segment is under 1% of traffic yet consumes over 10% of tokens, then give it its own SLO, routing pool and budget alert rather than letting it hide inside global percentiles.

Instrumentation placement also changes the numbers being compared across providers. A hosted API may report first-token time from its own edge, excluding client network and gateway queueing, while a self-hosted engine reports from scheduler admission. The gap can be 100 to 300 ms under load, larger than many optimisation wins. Normalise by measuring TTFT at one owned boundary, typically the gateway, for every route, and keep provider-reported timings as diagnostic fields. If two routes are compared for routing decisions, then only measurements taken at the same boundary with the same success definition should enter the decision.

### Sources
- [OpenTelemetry GenAI semantic conventions repository](https://github.com/open-telemetry/semantic-conventions-genai)
- [vLLM production metrics documentation](https://docs.vllm.ai/en/latest/design/metrics/)

## Cheat sheet
- TTFT = queue + prefill; total ≈ TTFT + TPOT × output tokens.
- Percentiles by segment (feature, length class, model); means mislead.
- Cost per successful task includes retries, tools, judges, cached/reasoning token rules.
- Attribute tokens/cost to prompt/model/harness versions to catch creep.
- Telemetry feeds capacity: prefill token rate + concurrent decode streams.

---
title: Chunked prefill and scheduler token budgets in vLLM
group: 17 · Latest AI systems design
order: 399
---
# Chunked prefill and scheduler token budgets in vLLM

## Definition
Chunked prefill is splitting a long prompt's prefill computation into smaller pieces that are interleaved with decode steps of running requests, instead of processing the entire prompt in one blocking step. A scheduler token budget is the maximum number of tokens — prefill plus decode — the engine processes per iteration, the knob that balances throughput against latency. Together they prevent long prompts from stalling token generation for everyone else.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| long prompt        |     | chunked prefill    |     | decode steps       |
|                    | --> | budget             | --> |                    |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- latency fairness ----+
```

## Intuition
Without chunking, one 32k-token prompt monopolises the GPU for its whole prefill; every streaming user sees a freeze (TPOT spike) and new requests wait. Chunking turns prefill into background work that shares each step with decodes: streaming stays smooth, at the cost of the long prompt's own TTFT stretching somewhat and some scheduling complexity.

## How it works / Formal theory
In vLLM-style scheduling, each engine step selects a batch under a token budget (max_num_batched_tokens) and a sequence limit (max_num_seqs). Decode requests each contribute 1 token per step (more with speculative decoding); prefill requests contribute a chunk sized to fill remaining budget. Priorities typically protect decode latency first, then allocate leftover budget to prefill chunks, possibly with fairness across waiting prefills.

```
per step: decode_tokens = running_seqs (x spec_tokens)
          prefill_chunk = min(remaining_budget, prompt_remaining)
          constraint: decode_tokens + prefill_chunk <= token_budget
```

Budget sizing trade-offs: larger budgets raise GPU utilisation and prefill throughput but increase step time, worsening TPOT and TTFT jitter; smaller budgets smooth latency but may underutilise compute, especially with few running sequences. The right budget depends on GPU compute, model size, typical concurrency and SLOs — it is an empirical tuning parameter, measured as tokens/sec/GPU at p95 TPOT/TTFT targets. Attention cost grows with context length, so a token of prefill at 100k context is not equal to one at 1k; some schedulers account for this approximately via chunk caps.

Interactions: prefix caching reduces prefill work before chunking applies; speculative decoding increases per-step decode tokens and competes for budget; disaggregated prefill removes the contention entirely by moving prefill to separate GPUs. Admission control (max_num_seqs, KV blocks) bounds how many decodes compete, protecting TPOT under overload at the cost of queue wait.

Failure signature of no chunking: TPOT p99 spikes correlated with long-prompt arrivals; with chunking mis-tuned too small, TTFT for long prompts balloons and throughput drops.

## Worked example
Hypothetical: a RAG chat service mixes 800-token questions with 24k-token document prompts. Without chunked prefill, TPOT p99 is 420ms (freezes during long prefills) while p50 is 35ms; users perceive stutter. Enabling chunked prefill with a token budget tuned by sweep (2k/4k/8k/16k) selects 8k: TPOT p99 falls to 95ms, long-prompt TTFT rises from 2.1s to 2.6s, overall tokens/sec/GPU drops 4%. A separate long-context pool was considered but rejected: traffic share of long prompts is only 6%, so chunking's small throughput tax beats fragmenting the fleet. Alerts added on TPOT p99 by length class to detect regressions when traffic mix shifts.

Scheduler behaviour under overload deserves explicit policy: when waiting requests exceed a threshold, admission control should shed or queue by priority rather than letting token budgets fragment across too many sequences, which degrades everyone's TPOT. Fairness between tenants also lives here — a tenant flooding long prefills can starve others unless per-tenant budget shares or separate pools enforce isolation. These policies should be load-tested with adversarial mixes, not just average traffic shapes, because scheduler pathologies appear at the edges.

## Comparisons & trade-offs
| Approach | Decode smoothness | Prefill TTFT | Throughput | Complexity |
|---|---|---|---|---|
| No chunking (prefill-first) | Poor under long prompts | Best for long prompt | High | Low |
| Chunked prefill | Good | Slightly worse | Slight tax | Medium |
| Decode-priority strict | Best TPOT | Prefill starvation risk | Medium | Medium |
| Disaggregated prefill | Best | Good | High, more GPUs | High |
| Separate pools by length | Good | Good | Fleet fragmentation | Medium |

## Failure modes & traps
- Token budget copied from a blog post for different GPU/model/concurrency; always sweep on your workload.
- Budget so large chunking is nominal; TPOT spikes persist.
- Budget so small prefill starves, TTFT explodes, GPU underutilised at low concurrency.
- Ignoring speculative decoding's extra decode tokens in budget accounting.
- Measuring only average TPOT; chunking's benefit is in the tail.
- Long-context attention cost making equal token chunks unequal in step time.

## Interview follow-ups
**Q: What problem does chunked prefill solve?** A: Head-of-line blocking: long prefills freezing decode streams and inflating TPOT tail latency.
**Q: How do you size the token budget?** A: Sweep on production-shaped load, optimising tokens/sec/GPU subject to p95/p99 TTFT and TPOT SLOs.
**Q: Chunked prefill vs disaggregation?** A: Chunking is a scheduler feature on shared GPUs with a small throughput tax; disaggregation isolates fully but needs more fleet and KV transfer machinery.
**Q: Effect on the long prompt itself?** A: TTFT stretches because its prefill shares steps with decodes; usually acceptable and bounded by budget share.
**Q: Interaction with prefix caching?** A: Cached prefix tokens skip prefill entirely; chunking applies to the uncached remainder.

## Cheat sheet
- Chunked prefill interleaves prompt processing with decodes under a per-step token budget.
- Protects TPOT tail; costs some long-prompt TTFT and a little throughput.
- Budget is empirical: sweep for tokens/sec/GPU at latency SLOs.
- Account for speculative tokens and long-context attention cost.
- Alternatives: length-based pools, disaggregated prefill.

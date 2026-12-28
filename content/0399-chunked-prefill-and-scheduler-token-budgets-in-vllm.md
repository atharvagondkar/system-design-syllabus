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

## Deep dive — derivations, edge cases and decision rules

### Step time is the real budget

A token budget is a proxy for step duration, and step duration is what streaming users feel as TPOT. A useful model splits step time into a fixed launch and scheduling term, a decode term growing with running sequences, and a prefill term growing with chunk size and context length through attention:

$$
t_{\text{step}}\approx t_0+\alpha B_{\text{decode}}+\beta C_{\text{prefill}}\left(1+\gamma \bar n_{\text{ctx}}\right),
$$

where $B_{\text{decode}}$ is decode batch size and $C_{\text{prefill}}$ the chunk. The context term is why equal token budgets produce unequal step times: a 2,048-token chunk attending over a 60k context costs more than the same chunk near the start of a short prompt. Long-prompt TTFT under chunking is then roughly the number of chunks multiplied by step time, but shared with competing prefills, so fairness policy decides whose chunks advance.

Consider a hypothetical code-completion service where most requests carry 1,500 tokens of file context, but repository-wide questions arrive with 64k tokens and need a first answer within 6 seconds. Decode concurrency is 96 sequences. With a 4,096-token budget, each step spends 96 tokens on decode and about 4,000 on prefill chunks, so one 64k prompt needs roughly 16 steps if it monopolises prefill allocation. At an illustrative 55 ms step time under that load, its prefill completes in about 0.9 s of scheduler time, but four simultaneous repository questions sharing the chunk allocation stretch each toward 3.5 s, before queueing. Halving the budget to 2,048 smooths TPOT, since prefill work per step falls, yet doubles chunk count and pushes the four-question case toward 7 s, breaching the target. Sensitivity to decode load is milder: doubling decode sequences to 192 consumes only 96 extra budget tokens, but raises $\alpha B_{\text{decode}}$ and KV pressure, so TPOT degrades through batch physics rather than budget arithmetic.

Speculative decoding changes the accounting because each sequence may verify several tokens per step; a budget tuned without speculation silently becomes a larger effective step when speculation is enabled. Prefix cache hits remove tokens from prefill entirely, so a workload with high hit rates can afford a larger nominal budget. Priority inversion is another edge: strict decode priority protects streaming, but a continuous stream of new decodes can starve a long prefill indefinitely, converting a TPOT problem into a TTFT timeout. Admission control interacts as well, since admitting more sequences than KV space supports causes preemptions that waste the very budget chunking was protecting.

Measurement should therefore separate step time by composition: steps with no prefill, steps with small chunks, steps with large chunks at long context. A single TPOT percentile blends these regimes and hides which knob to turn.

Rules: if TPOT p99 spikes correlate with long-prompt arrivals, then enable or tighten chunking before adding GPUs. If long-prompt TTFT breaches while TPOT has slack, then raise the budget or reserve a minimum prefill share per step. If step time grows faster than chunk size at long context, then cap chunks by context-aware cost rather than raw tokens. If speculative decoding is enabled, then re-sweep the budget, because per-step token counts changed meaning. If prefill starvation appears under sustained decode load, then add aging or guaranteed chunk allocation for waiting prompts.

Fairness across tenants adds a second scheduling dimension beyond decode protection. A tenant submitting many long prompts can consume most prefill chunks while others wait, even though each individual request is legitimate. Per-tenant chunk quotas or weighted fair queueing over prefill allocation bound that capture, at the cost of idle budget when one tenant is absent. If quotas leave budget unused while prompts wait, then implement work-conserving borrowing so spare chunks flow to whoever can use them, with debt accounting to restore fairness when the starved tenant returns.

### Sources
- [Sarathi: Efficient LLM Inference by Piggybacking Decodes with Chunked Prefills](https://arxiv.org/abs/2308.16369)
- [Taming Throughput-Latency Tradeoff in LLM Inference with Sarathi-Serve](https://arxiv.org/abs/2403.02310)

## Cheat sheet
- Chunked prefill interleaves prompt processing with decodes under a per-step token budget.
- Protects TPOT tail; costs some long-prompt TTFT and a little throughput.
- Budget is empirical: sweep for tokens/sec/GPU at latency SLOs.
- Account for speculative tokens and long-context attention cost.
- Alternatives: length-based pools, disaggregated prefill.

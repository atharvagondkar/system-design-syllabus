---
title: Continuous profiling and flame graphs
group: 12 · Observability
order: 244
---
# Continuous profiling and flame graphs

## Definition
Continuous profiling is always-on, low-overhead sampling of where running programs spend CPU time (and increasingly memory allocations, locks, and I/O wait), aggregated into flame graphs and diff views per service and version. A flame graph visualises sampled stack traces: width is proportion of samples, depth is call stack, so the widest plateaus are the hottest code paths. Unlike ad-hoc profiling on a laptop, continuous profiling captures production behaviour — real traffic, real data shapes, the pathological tenant — and keeps history, so 'what changed in the deploy that doubled CPU?' becomes a diff, not a guess.

## Intuition
Traces tell you a request took 800 ms in the pricing service; profiling tells you 600 ms of it was JSON serialisation of an oversized object, or a regex, or GC. It is the missing zoom level between span and source line. Because sampling overhead is typically 1–5%, it can run everywhere always, turning performance from folklore ('the DB is slow') into attributed percentages per function.

## Diagram

```
[Fleet: sampling profiler 10-100 Hz] --> [Aggregated stacks]
                                              |
                                              v
                                    [Flame graph: width = CPU share]
```

## How it works / Formal theory
**How sampling works.** A profiler interrupts threads at a fixed frequency (commonly 10–100 Hz; eBPF-based agents like Parca/Pyroscope/Grafana Alloy sample without code changes, language agents like async-profiler for JVM or pprof for Go give richer stacks) and records stack traces. Aggregated over minutes and thousands of instances, sample counts estimate time share: a function in 30% of samples consumes ~30% of CPU. Statistical error shrinks with samples: at 100 Hz across 100 instances for 60 s you have 600,000 samples, so a 1% function is measured to roughly ±0.04 percentage points — plenty for optimisation decisions. Wall-clock vs CPU profiling matters: CPU profiles miss lock/IO waiting; wall-clock or off-CPU profiling captures blocked time, complementing traces.

**Flame graph reading.** X-axis is not time; it is alphabetical/merged stack width. Look for wide, flat plateaus (hot leaf functions), deep towers (recursion/layering), and compare diff flame graphs (red = grew, green = shrank) between versions or before/after an incident. Icicle graphs invert the orientation; the information is identical.

**Uses.** (1) Cost: find the top CPU consumers fleet-wide; a 10% saving on a 5,000-core fleet is 500 cores. (2) Regressions: diff profiles per deploy in CI/CD gates — block or flag releases whose hot path grows beyond a threshold. (3) Incidents: CPU saturation with flat traffic usually has a profile signature (retry loop, pathological input, GC thrash). (4) Memory: allocation profiling finds leak and churn sources; heap profiles complement. (5) Right-sizing: services whose profiles show idle spinning or oversized thread pools.

**Caveats.** Sampling misses very short-lived functions (fine — they are not the cost), inlining and JIT can blur attribution, native/interpreted stacks need symbolisation pipelines, and profiles can leak sensitive function/tenant names — treat profile storage as internal data with access control. Overhead must be measured per runtime; interpreted languages with agent-based profiling cost more than eBPF sampling.

## Worked example
Hypothetical: a search service runs 800 cores at peak; finance asks for 20% cost reduction. Continuous profiles show 34% of CPU in JSON serialisation, 18% in a stemming function, 12% GC. The team switches serialisation to a streaming encoder with field filtering (34% → 15%), caches stemming for repeated terms (18% → 9%), and tunes heap/GC (12% → 8%). Modelled saving ≈ 32% of CPU, verified by diff flame graph after rollout; fleet shrinks to ~550 cores at the same p99, saving roughly 250 cores continuously. Without profiles, the same effort might have optimised the query planner (4% of CPU) for a month. Numbers illustrative; the discipline — optimise by measured share, verify by diff — is the point.

## Comparisons & trade-offs
| Technique | Captures | Overhead | Best for | Limits |
|---|---|---|---|---|
| eBPF sampling (Parca/Pyroscope) | CPU stacks, all languages | ~1–2% | Fleet-wide always-on | Symbolisation, interpreted frames |
| Language agents (pprof, async-profiler) | CPU, alloc, locks, wall | 1–5% | Deep per-service analysis | Per-language rollout |
| Ad-hoc profiler (laptop/staging) | Controlled experiments | N/A | Reproducible bugs | Not production data/traffic |
| Tracing | Cross-service latency | Sampling-dependent | Where time goes between services | Not within-process CPU |
| APM method timing | Instrumented methods | Medium | Business transaction view | Blind to uninstrumented code |

## Failure modes & traps
- **Optimising by intuition** the function that feels slow instead of the widest plateau in the profile.
- **Reading flame graph width as time order**; x-axis is merged samples, not a timeline.
- **CPU-only profiling** for a latency problem dominated by lock/IO waiting — use wall/off-CPU views.
- **Profiling only in staging**, where data shapes and traffic mix never reproduce the production hotspot.
- **Ignoring GC/allocator frames** as 'runtime noise' when they are 15% of fleet cost.
- **No version tagging** on profiles, making deploy diffs impossible.

## Interview follow-ups
**Q: How much overhead is acceptable?** A: Typically 1–5% CPU for sampling profilers; eBPF at the low end. Measure per runtime, cap sampling frequency, and treat overhead as the price for fleet-wide cost visibility — it usually pays for itself in one optimisation.

**Q: Flame graph versus trace waterfall?** A: Waterfall is one request across services over time; flame graph is aggregated stack samples across many requests/processes. Traces localise to a service/span, profiles localise to functions inside it.

**Q: How do diff flame graphs help deploys?** A: Comparing profile share before/after a release shows exactly which functions grew or shrank, catching performance regressions that latency dashboards only hint at, and verifying optimisations actually landed.

**Q: Sampling frequency trade-off?** A: Higher frequency resolves smaller functions faster but costs overhead and storage. Fleet aggregation compensates: many instances × minutes of samples give statistical precision even at 10–20 Hz.

**Q: What besides CPU?** A: Allocation/heap profiling for memory churn and leaks, lock contention, and off-CPU/wall-clock for blocking — chosen by whether the symptom is cost, OOM, or latency.

## Deep dive — derivations, edge cases and decision rules

**Sampling statistics: how many samples buy how much certainty.** A sampling profiler estimates a function's CPU share $p$ by the fraction of samples $\hat{p}$ whose stacks include it. Samples are (approximately) Bernoulli draws, so the standard error is $\sqrt{p(1-p)/n}$ for $n$ samples, and detecting a change of size $\delta$ in share with confidence multiplier $z$ requires roughly

$$n \approx \frac{z^2 \, p(1-p)}{\delta^2}$$

samples in each of the before and after profiles. Two consequences follow. First, rare functions are expensive to measure precisely: halving $\delta$ quadruples $n$. Second, fleet aggregation is the profiler's superpower — $n$ grows with instances and time, so a modest per-instance frequency yields tight estimates, provided the fleet is homogeneous enough that averaging is meaningful. The catch is that samples from one process are autocorrelated (a long-running hot loop yields consecutive similar stacks), so effective $n$ is smaller than raw $n$; treat the formula as a lower bound and prefer longer windows over higher frequency when chasing small deltas. Overhead also has a mechanism worth naming: each sample costs stack unwinding, which grows with stack depth and frame-pointer availability, so deep interpreted stacks cost more per sample than shallow native ones at the same frequency.

**Second example (hypothetical).** A recommendation service runs 40 instances sampled at 20 Hz. Over a 10-minute window that is $40 \times 20 \times 600 = 480{,}000$ samples. A ranking function at $p = 2.5\%$ share has standard error $\sqrt{0.025 \times 0.975 / 480{,}000} \approx 0.023$ percentage points, so a regression to 2.9% after a deploy is about 17 standard errors — unmistakable in a diff profile. Sensitivity: shrink the fleet to 4 instances (a small internal service) and the same window gives 48,000 samples; the standard error grows by $\sqrt{10}$ to about 0.07 points, and a 2.5%-to-2.65% drift becomes marginal. Doubling sampling frequency to 40 Hz on the small fleet recovers only a factor $\sqrt{2}$ in precision while roughly doubling unwinding overhead — extending the window to an hour is usually the cheaper precision. Conversely, on the 40-instance fleet, halving frequency to 10 Hz still resolves the regression easily, so overhead can be traded away.

**Edge cases beyond the usual list.** Timer aliasing: if sampling frequency harmonises with a periodic workload (a 100 Hz profiler watching a 100 Hz batch tick), samples systematically hit the same phase and shares distort; jittered sampling exists for this reason. Safepoint bias in some JVM profilers over-attributes time to code near safepoints. Short-lived processes — cron jobs, serverless invocations, CLI tools — may exit before accumulating samples and vanish from fleet profiles while still costing money. CPU throttling under container limits makes wall-clock and CPU profiles diverge in confusing ways: the process is runnable but not running. Symbol files mismatched to the deployed binary produce plausible-looking but wrong function names, worse than honest hex addresses. Kernel time attributed to whichever user stack was interrupted can mislead optimisation toward innocent callers.

**Decision rules.** If the goal is fleet cost reduction, then profile CPU continuously everywhere at modest frequency, because aggregation supplies precision and the widest plateau is the target. If the symptom is latency with low CPU, then switch to wall-clock or off-CPU profiling, because CPU samples structurally cannot see blocking. If a diff between versions is within a few standard errors, then extend the window before concluding, because acting on noise wastes the optimisation budget. If a service is small or short-lived, then raise frequency or use instrumentation-based timing for that service specifically, because fleet aggregation cannot rescue it.

### Sources
- [Grafana Pyroscope: What is continuous profiling?](https://grafana.com/docs/pyroscope/next/introduction/continuous-profiling/)
- [Brendan Gregg: Flame Graphs](https://www.brendangregg.com/flamegraphs.html)

## Cheat sheet
- Sampling stacks at 10–100 Hz; width in flame graph = share of samples ≈ share of CPU.
- eBPF agents for fleet-wide always-on; pprof/async-profiler for language depth.
- Diff profiles per deploy to catch regressions and verify optimisations.
- CPU vs wall/off-CPU: cost problems vs latency/blocking problems.
- Optimise the widest plateau; 30% function halved beats 3% function eliminated.

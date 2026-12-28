---
title: Amdahl's Law and parallelisation limits
group: 2 · Fundamentals
order: 30
---
# Amdahl's Law and parallelisation limits

> 2.2 Performance concepts · Priority P2

## Definition

Amdahl's Law bounds the speedup from parallelising a task: if a fraction s of the work is inherently serial and (1−s) parallelises perfectly across N workers, maximum speedup is

```text
speedup(N) = 1 / ( s + (1-s)/N )
as N -> infinity:  speedup_max = 1/s
```

A task that is 10% serial can never run more than 10x faster, however many workers are added; 5% serial caps at 20x; 1% serial caps at 100x.

## Intuition

Every system has a serial core: a lock, a single primary accepting writes, a coordinator, a sequential pipeline stage, one hot partition. Parallelism accelerates everything around that core and then stops helping. Amdahl's Law turns "just shard it / add workers" into a quantitative question — what fraction remains serial, and what does the curve look like — which is exactly where scaling designs succeed or stall.

## Diagram

```text
Task: [serial 10%][parallel 90% split over N workers]
Speedup = 1 / (s + (1-s)/N)     s=0.10 -> max 10x, however large N
        N=1: 1x    N=10: ~5.3x    N=100: ~9.2x    N=inf: 10x
Shrink the serial part; adding workers cannot.
```

## How it works / Formal theory

Speedup table:

```text
serial s   N=4     N=16    N=64    N=inf
20%        2.5x    4.0x    4.7x    5x
10%        3.1x    6.4x    8.8x    10x
5%         3.5x    9.1x    15.4x   20x
1%         3.9x    13.9x   39x     100x
```

Diminishing returns arrive early: with s=10%, going from 16 to 64 workers (4x cost) buys 6.4x→8.8x. The economic optimum is usually where marginal speedup per worker flattens, well before the asymptote.

In distributed systems the "serial fraction" wears disguises:

```text
- single-writer primary: all writes serialise through one node
- global lock / leader election / consensus quorum latency
- hot partition: fraction of traffic pinned to one shard
- sequential pipeline stage: one slow consumer in a chain
- coordination per request: 2PC, distributed transaction commit
- client-side serial work: rendering, single-threaded JS
```

Gustafson's Law is the optimistic counterpart: if problem size grows with workers (weak scaling), serial fraction shrinks in relative terms. Throughput-oriented systems often live in Gustafson territory (more users, more shards), while latency-oriented single-request speedup lives under Amdahl. Knowing which regime you are in prevents misapplied pessimism or optimism.

Overheads make reality worse than the law: coordination, data shuffling, stragglers (the slowest worker gates the batch — tail latency again), and contention that grows with N can make speedup peak and then decline (universal scalability law territory).

## Worked example (hypothetical)

Hypothetical report generation: 100 s single-threaded; data fetching/aggregation 90% parallelisable, final merge/render 10% serial.

```text
N=10:  speedup = 1/(0.10+0.90/10) = 5.3x  -> ~19 s
N=100: speedup = 1/(0.10+0.009)   = 9.2x  -> ~11 s
N=inf: 10x -> 10 s floor
```

Engineering conclusion: 10 workers capture most value; effort should go to shrinking the serial merge (streaming render, pre-aggregation) rather than buying 100 workers. Distributed analogue (hypothetical): sharding a database where 15% of queries are cross-shard scatter-gather coordinated by one node — that coordination fraction caps scaling benefit and argues for partition-key redesign so queries become single-shard.

```text
speedup
 10x | - - - - - - - - - asymptote 1/s
     |              ___---
  5x |         __--
     |      _-
     +---------------------------- workers N
```

## Comparisons & trade-offs

| Response to serial bottleneck | Effect | Cost |
|---|---|---|
| Add workers | Speedup until curve flattens | Idle capacity, coordination |
| Shrink serial fraction | Raises the ceiling itself | Redesign: partition, precompute |
| Pipeline serial stage | Overlap with parallel work | Complexity, latency unchanged per item |
| Approximate/relax exactness | Removes coordination | Accuracy/consistency trade |
| Accept and bound | Predictable ceiling | Capacity plan must respect it |

## Failure modes & traps

- **Assuming linear scaling**: budgeting 64 shards = 64x throughput with a serial coordinator in path.
- **Optimising the parallel part**: making the 90% faster while the 10% serial dominates wall time.
- **Ignoring stragglers**: batch completion waits for slowest worker; tail grows with N.
- **Coordination growth**: all-to-all communication turns speedup negative at large N.
- **Wrong regime**: applying Amdahl pessimism to throughput scaling where work grows with fleet (Gustafson).

## Interview follow-ups

**Q: Sharding gave only 3x from 16 shards — why?**
A: Serial fraction ~20% (cross-shard queries, hot shard, coordinator); measure where time serialises.

**Q: How to raise the ceiling?**
A: Reduce s: better partition key, remove global lock, precompute, relax coordination.

**Q: Amdahl vs Gustafson in interviews?**
A: Fixed problem latency → Amdahl; growing workload throughput → Gustafson. State the regime.

**Q: Where is the serial fraction in a feed system?**
A: Fan-out for celebrity accounts, timeline merge, or the primary write path — depends on design.

**Q: When to stop adding workers?**
A: When marginal speedup per unit cost falls below alternatives (shrinking s, caching, approximation).

## Deeper mechanics

Measuring the serial fraction in practice uses profiling rather than guessing: time spent waiting on locks, single-threaded stages, coordinator RPCs and the slowest shard reveals where wall-clock serialises. In data-parallel jobs, skew is the usual culprit — one partition holding half the data makes the parallel fraction effectively serial regardless of worker count, which is why partition-key choice and skew handling (salting, splitting hot keys, two-phase aggregation) are Amdahl interventions. Speculative execution, running duplicate copies of straggler tasks and taking the first finisher, attacks the tail component of serial time at modest extra cost. For request-serving systems the analogous move is hedged requests. The economic framing completes the picture: each doubling of workers costs roughly double while speedup increments shrink, so the optimum is an explicit cost-benefit point, and remaining budget is usually better spent shrinking the serial fraction or caching its results. Stating that optimum, rather than maximising worker count, is the mature answer.

## Deep dive — derivations, edge cases and decision rules

### The derivation, and where reality departs from it

Normalise single-worker execution time to 1, with serial fraction $s$ and parallel fraction $1-s$ spread perfectly over $N$ workers. Execution time becomes $s + (1-s)/N$, so speedup is

$$
S(N) = \frac{1}{s + \frac{1-s}{N}}, \qquad \lim_{N \to \infty} S(N) = \frac{1}{s}
$$

The marginal value of workers collapses quickly: differentiating, each added worker helps in proportion to $(1-s)/N^2$ scaled by $S(N)^2$, so returns diminish quadratically even before overheads. Real systems add terms Amdahl's original model omits. Coordination cost often grows with $N$ — consensus rounds, shuffle traffic, all-to-all exchange scaling as $N$ or $N^2$ messages — giving an effective time model like $T(N) = s + (1-s)/N + kN$ for some per-worker overhead $k$, which has a finite optimum where the parallel term's savings equal overhead growth, after which speedup declines. Measured speedup curves that peak and fall are therefore normal, and the peak, not the asymptote, is the operating target. Stragglers add a statistical serial term: batch completion waits for the slowest of $N$ workers, whose expected time grows with $N$, manufacturing an effective $s$ that rises with fleet size.

Gustafson's counterpoint changes the question: if problem size scales with $N$ so parallel work per worker stays constant while serial work stays fixed, scaled speedup is $S = s + N(1-s)$ in the scaled formulation, near-linear for small $s$. Throughput systems serving more users with more shards live in this regime; a single request's latency does not. Misclassifying the regime is the most common analytical error — applying Amdahl pessimism to capacity planning, or Gustafson optimism to a latency budget.

### Second worked example (hypothetical): sensitivity to serial fraction and overhead

Hypothetical: a nightly aggregation runs in 60 minutes on one worker. Profiling shows 4% serial (final merge and metadata commit), so the ceiling is $1/0.04 = 25\times$, a 2.4-minute floor. With $N = 16$ workers, $S = 1/(0.04 + 0.96/16) = 10\times$, finishing in 6 minutes. Quadrupling to $N = 64$ gives $S = 1/(0.04 + 0.015) \approx 18.2\times$, about 3.3 minutes — four times the fleet for under twice the speed. Halving the serial fraction to 2% instead, by parallelising the merge, yields at $N = 16$ a speedup of $1/(0.02 + 0.98/16) \approx 12.3\times$ and raises the ceiling to $50\times$; at $N = 64$ it reaches about $28.6\times$. Sensitivity to measurement error is severe: if true $s$ is 8% rather than 4%, the $N = 64$ speedup falls to about $10.6\times$, barely better than 16 workers under the original estimate. Adding coordination overhead of a hypothetical 0.1% of runtime per worker, $k = 0.001$, moves the optimum near $N \approx \sqrt{(1-s)/k} \approx 31$ workers, beyond which the job slows down. The ordering of investments follows: measure $s$ honestly, shrink it, then buy workers up to the flat part of the curve.

### Edge cases and failure analysis

Skew is the distributed-systems disguise of serial fraction: if one partition holds half the data, half the work is effectively serial regardless of worker count, and no fleet size fixes a hot key — salting, splitting, or two-phase aggregation must change the data distribution itself. Serial fractions also hide in client-side work (rendering, single-threaded scripting), in lock hold times that grow with contention, and in sequential pipeline stages where one slow consumer caps end-to-end throughput while every other stage idles. Amdahl analysis fails when $s$ is not constant: caches warm up, coordination grows, and the serial phase itself may slow under load, so a speedup curve measured at small $N$ extrapolates badly. Speculative execution and hedged requests attack the straggler component by duplicating slow work and taking the first finisher, trading extra capacity for a thinner effective tail. Optimising the parallel fraction when $s$ dominates is the classic wasted effort the law exists to prevent.

### Decision rules

- Profile to measure the serial fraction before buying parallelism; if $s$ exceeds about 10%, worker count beyond roughly 16 buys little and redesign buys more.
- Spend first on shrinking $s$ (partition-key fixes, pre-aggregation, removing global locks, relaxing coordination) because it raises the ceiling itself.
- Stop adding workers where marginal speedup per unit cost falls below the next alternative; state that optimum explicitly in capacity plans.
- Classify the regime before quoting the law: fixed-size latency work is Amdahl, growing-work throughput is Gustafson.
- Watch for speedup that peaks then declines as $N$ grows; that signature means coordination or contention, not insufficient workers.
- Handle skew and stragglers as serial-fraction problems: split hot keys, use two-phase aggregation, and speculate on slow tasks.

### Sources

- [Amdahl, Validity of the single processor approach to achieving large scale computing capabilities, AFIPS (1967)](https://doi.org/10.1145/1465482.1465560)
- [Gustafson, Reevaluating Amdahl's Law, Communications of the ACM (1988)](https://doi.org/10.1145/42411.42415)

## Cheat sheet

- speedup(N) = 1/(s + (1−s)/N); ceiling = 1/s.
- s=10% → max 10x; most gains arrive by N≈16.
- Serial disguises: primary writer, hot partition, coordinator, lock.
- Shrink the serial fraction to raise the ceiling; workers only approach it.
- Throughput scaling with growing work is Gustafson territory.

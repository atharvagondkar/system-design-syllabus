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

## Cheat sheet

- speedup(N) = 1/(s + (1−s)/N); ceiling = 1/s.
- s=10% → max 10x; most gains arrive by N≈16.
- Serial disguises: primary writer, hot partition, coordinator, lock.
- Shrink the serial fraction to raise the ceiling; workers only approach it.
- Throughput scaling with growing work is Gustafson territory.

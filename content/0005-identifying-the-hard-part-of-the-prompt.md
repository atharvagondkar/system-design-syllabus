---
title: Identifying the hard part of the prompt
group: 1 · Interview method & communication
order: 5
---
# Identifying the hard part of the prompt

> 1.1 Framing the problem · Priority P0

## Definition

The **hard part** (crux) of a design prompt is the one sub-problem whose difficulty is intrinsic — where scale, consistency, ordering or skew forces a non-obvious mechanism — while the rest is competent plumbing. Examples: fan-out to millions of followers, exactly-once payment effects, a hot partition (one viral key), global ordering, low-latency geospatial matching, or counting accurately at high write rates.

## Intuition

Interview time is scarce and grading is concentrated. A candidate who spends thirty minutes on CRUD endpoints and five on the crux scores below one who sketches the plumbing in ten and spends twenty-five where the physics bites. Naming the crux early also signals seniority: it shows you can distinguish a system that is merely large from one that is genuinely hard, and it invites the interviewer to steer the deep dive to where they intended.

## Diagram

```text
Prompt --> Requirements --> Scale estimate
                                |
              +-----------------+-----------------+
              v                 v                 v
        Hot key/skew?     Consistency?      Fan-out?
              |                 |                 |
              +---------> THE HARD PART <---------+
                                |
                                v
              Deep dive here; standard boxes elsewhere
```

## How it works / Formal theory

Find the crux by stress-testing each requirement against four multipliers:

```text
1. Scale x100      which component saturates first, and why?
2. Skew            what if 1% of keys/users take 90% of traffic?
3. Failure         what if a node/AZ/region dies mid-operation?
4. Adversary/time  duplicates, retries, out-of-order, clock skew?
```

The component that breaks under the mildest multiplier is usually the crux. Quantify it: a component is the bottleneck when its required throughput exceeds a known ceiling.

```text
single primary DB writes      ~10k-50k simple writes/s (hardware dependent)
single partition/key          one node's throughput; no fleet size helps
fan-out amplification         writes_out = writes_in x audience_size
coordination (2PC/consensus)  latency >= 1-2 RTT to quorum; throughput capped
global counter                serialises on one row/key unless sharded
```

Common prompt-to-crux mapping:

```text
feed/timeline     -> fan-out + hot (celebrity) accounts
chat              -> ordering per conversation, presence, offline delivery
booking/payments  -> atomicity, idempotency, double-spend prevention
search            -> index freshness vs query latency, ranking at scale
rate limiter      -> distributed counting accuracy vs latency
ride hailing      -> geospatial index, matching under churn
URL shortener     -> key generation uniqueness, hot-link caching
notifications     -> fan-out, dedup, provider rate limits, retries
```

State the crux as a sentence with numbers: "The hard part is timeline reads at 700k QPS with authors who have 50M followers; everything else is standard." Then allocate time accordingly and return to plumbing only as needed to support the deep dive.

## Worked example (hypothetical)

Prompt: "Design a view counter for videos" (hypothetical: 1B views/day ≈ 11,600/s average, 50,000/s peak, concentrated on trending videos).

Naive design — increment a row per view — serialises updates on hot rows: a viral video at 20,000 views/s would need 20,000 row updates/s on one key, contending locks and WAL. The crux is **accurate-enough counting under hot-key write skew**, not storage. Solution shape: count in memory per edge/server with periodic flush, or shard the counter into N sub-counters and sum on read.

```text
view event -> edge aggregator (in-memory counts, 5-10s window)
           -> queue -> counter service -> sharded counters (video_id, shard)
read       -> sum shards (cached total, refreshed periodically)
```

Maths: aggregating 10 s windows at 1,000 edge nodes cuts writes from 50,000/s to at most 100 flushes/s per hot video. Trade-off stated: counts lag seconds and a crashed aggregator loses its window — acceptable for view counts, unacceptable for billing. That acceptability judgement is the interview signal.

## Comparisons & trade-offs

| Signal in prompt | Likely crux | First mechanism to discuss |
|---|---|---|
| "Millions of followers" | Fan-out amplification | Hybrid push/pull |
| "Never double-charge" | Exactly-once effect | Idempotency keys, ledger |
| "Real-time, global" | Latency vs consistency | Regional cells, eventual sync |
| "One item goes viral" | Hot partition | Key splitting, cache, aggregation |
| "Exact ranking/counts" | Coordination cost | Sharded counters, approx sketches |
| "Works offline" | Sync/conflict resolution | CRDTs, vector clocks, LWW policy |

## Failure modes & traps

- **Treating every box as equally hard**: uniform depth means shallow everywhere; graders look for depth at the crux.
- **Crux by fashion**: declaring "we need Kafka and Kubernetes" without identifying which requirement forces them.
- **Missing skew**: designing for average keys when one key carries the load.
- **Solving a harder problem than asked**: exactly-once global ordering for a like counter wastes the budget that accuracy-per-dollar needed.
- **Never naming it**: even a correct deep dive earns less if the interviewer cannot tell you chose it deliberately.

## Interview follow-ups

**Q: Two candidate cruxes — how choose?**
A: Pick the one with tighter physics (lower ceiling, worse skew) and mention the runner-up as the second deep dive if time allows.

**Q: Interviewer redirects your deep dive. Response?**
A: Follow immediately; their redirect reveals the intended crux. Park your topic in one sentence.

**Q: How do you verify a crux quantitatively?**
A: Compare required rate to a component ceiling: QPS per partition, writes per row, RTTs per operation, bytes per link.

**Q: Prompt seems trivial (URL shortener). Where is depth?**
A: Key uniqueness without coordination, hot-link cache behaviour, abuse/rate limiting, analytics pipeline — pick per stated scale.

**Q: What if the crux is operational, not algorithmic?**
A: Say so: multi-region failover, backfill, or schema migration under load can be the real difficulty; design the runbook, not just boxes.

## Deep dive — derivations, edge cases and decision rules

### Finding the crux as a saturation inequality

A sub-problem is the hard part when its required rate exceeds a ceiling that adding ordinary machines cannot raise. Formalise each candidate as a utilisation $\rho_i = \lambda_i / \mu_i$, where $\lambda_i$ is demanded throughput and $\mu_i$ is the ceiling of the tightest resource it touches: one partition, one row lock, one leader, one network link, one quorum round trip. Components with $\rho_i \ll 1$ are plumbing regardless of how many boxes they occupy. The crux is the candidate whose $\rho_i$ approaches or exceeds $1$ under the mildest stress multiplier, or whose $\mu_i$ is fixed by physics rather than budget. Coordination gives the cleanest example: a consensus commit needs at least one round trip to a quorum, so throughput per key is bounded by roughly $1/\text{RTT}$ for serialised operations, and batching or pipelining — not more nodes — is the only escape. Skew produces the same signature through a different route: if a fraction $p$ of traffic hits one key, that key's ceiling caps total system throughput at $\mu_{\text{key}}/p$, so a viral item at $p = 0.2$ on a partition sustaining $20{,}000$ ops/s limits the whole service to $100{,}000$ ops/s no matter how large the fleet grows.

$$
\rho_i = \frac{\lambda_i}{\mu_i}, \qquad
\lambda_{\text{system,max}} = \min_i \frac{\mu_i}{p_i}
$$

The second relation, a bottleneck form of the universal scalability argument, is the sentence to say aloud: name the minimising term, quantify it, and the deep dive has chosen itself.

### Second worked example and sensitivity (hypothetical)

Hypothetical prompt: "Design a leaderboard for a mobile game with 50M players, scores updating after each 3-minute match, top-100 board refreshed in near real time, plus each player's exact rank." Score writes average $50\text{M}/180 \approx 278{,}000$ updates/s at peak concurrency if everyone plays at once; realistically a tenth concurrent gives about $28{,}000$/s. Maintaining a globally sorted structure is not the crux — a sharded sorted set handles that — but exact rank for an arbitrary player is: rank is a count of all scores above yours, a global aggregate that naive designs compute by scanning. Sensitivity separates the two requirements. Top-100 alone is easy with per-shard heaps merged periodically. Exact rank within, say, $\pm 0.1\%$ is achievable with a Fenwick tree over score buckets: bucket scores into $10^5$ bins, maintain counts per bin with sharded counters, and rank becomes a prefix sum over bins, updated in $O(\log 10^5)$ per score change. Exact rank with zero error at $28{,}000$ updates/s forces either a single serialised structure or expensive distributed order statistics. The clarifying question "how exact, how fresh" therefore determines whether the crux exists at all, which is precisely the judgement interviewers probe.

### Edge cases and failure analysis

Cruxes hide in operational corners: backfilling a new index over petabytes while serving traffic, migrating a partition key without downtime, or expiring data under a deletion deadline can each be harder than the steady-state design. Adversarial input manufactures cruxes that averages conceal — credential stuffing turns a login endpoint into a rate-limiting and cost-amplification problem, and a single tenant's bulk import can starve interactive traffic sharing the same partitions. Time is another adversary: clock skew breaks last-writer-wins ordering, leap seconds and daylight-saving transitions break naive scheduling, and retries after timeouts convert at-least-once delivery into duplicate effects unless idempotency is designed in. The diagnostic failure is solving a fashionable crux instead of the present one: introducing consensus for a counter that tolerates $1\%$ error spends latency and availability buying precision nobody requested, while the actual hot partition goes unaddressed.

### Decision rules and thresholds

Stress each requirement with four multipliers — scale $100\times$, skew to one key, loss of a zone, and duplicated or reordered requests — and rank candidates by the multiplier at which $\rho_i$ crosses $1$. Deep-dive the winner; give everything else a named standard mechanism in one sentence each. If two candidates tie, prefer the one whose ceiling is physical (round trips, single-key serialisation) over one whose ceiling is merely economic, because money fixes the second during the interview narrative and nothing fixes the first. State the acceptability judgement that dissolves or confirms the crux — tolerated staleness, error, or loss — before proposing machinery, and invite redirection once, early, since the interviewer's intended crux outranks your inferred one.

### Sources

- Dean and Barroso, The Tail at Scale, Communications of the ACM 56(2), 2013: https://research.google/pubs/the-tail-at-scale/
- Google, Site Reliability Engineering, Addressing Cascading Failures: https://sre.google/sre-book/addressing-cascading-failures/

## Cheat sheet

- Stress with scale x100, skew, failure, retries/disorder; first break = crux.
- Ceilings: single partition = one node; fan-out multiplies writes; consensus costs RTTs.
- Name crux with numbers in minute five; budget deep-dive time to it.
- Plumbing gets a sketch; the crux gets mechanisms, maths and failure modes.
- Acceptability judgement (lag/loss tolerated?) is part of the solution.

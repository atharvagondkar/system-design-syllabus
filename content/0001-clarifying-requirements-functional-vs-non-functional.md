---
title: Clarifying requirements: functional vs non-functional
group: 1 · Interview method & communication
order: 1
---
# Clarifying requirements: functional vs non-functional

> 1.1 Framing the problem · Priority P0

## Definition

**Functional requirements** state what the system does for a named actor: create a short URL, follow a user, reserve a seat, search by keyword. Each is testable as an input-output behaviour. **Non-functional requirements (NFRs)** state how well it does it under stated conditions: throughput, p99 latency, availability, consistency, durability, security, cost ceiling, retention. A requirement such as "fast search" is neither; "keyword search over 500M documents returns the top 20 in p99 < 300 ms at 20,000 QPS" is an NFR attached to a functional requirement.

## Intuition

The prompt is a product name, not a specification. "Design Twitter" could mean a timeline for 1,000 employees or a global feed for 300M daily users; the architectures share almost nothing beyond boxes labelled service and database. Clarification converts an ambiguous noun into a bounded engineering problem. Interviewers reward this because real design failures usually begin as scope failures: building realtime delivery nobody asked for, or omitting payments correctness that was the entire point.

Spend roughly the first 3–5 minutes of a 45-minute interview here. Ask few, high-leverage questions, propose defaults when the interviewer is indifferent, and write the agreed scope where it stays visible.

## Diagram

```text
Prompt: "design X"
        |
        v
+-------------+   +--------------+   +---------------+
| Actors +    |-->| Functional   |-->| NFR per op:   |
| journeys    |   | scope/non-   |   | QPS, p99,     |
+-------------+   | goals        |   | consistency   |
                  +--------------+   +-------+-------+
                                             |
                                             v
                              Architecture sized to agreed scope
```

## How it works / Formal theory

Work through five buckets, in order:

```text
1. Actors & journeys   who does what, in what sequence?
2. Functional scope    core operations; explicit non-goals
3. Scale               DAU/MAU, reads:writes, peak factor, geography
4. Quality targets     p50/p99 latency, availability, consistency per operation
5. Constraints         data retention, compliance, budget, existing systems
```

For each core operation capture a row:

```text
operation | actor | input/output | volume | latency | consistency | failure cost
post_tweet| user  | 280 chars    | 5k/s   | p99 500ms| own-reads   | retryable
timeline  | user  | 20 posts     | 300k/s | p99 200ms| stale ok    | empty ok
```

Consistency and latency belong **per operation**, not to the system as a whole. A social app can tolerate a follower count that is minutes stale while requiring that a user sees their own post immediately (read-your-writes) and that a deleted post eventually disappears everywhere. Collapsing these into "eventually consistent" loses the design signal.

Useful quantifying relations once scale is named:

```text
avg QPS   = DAU x actions_per_user_per_day / 86,400
peak QPS  = avg QPS x peak_factor        (typically 2-5x; events 10x+)
storage/yr = writes/day x bytes/write x 365 x replication_factor
```

## Worked example (hypothetical)

Prompt: "Design a URL shortener." Clarifying questions: create and redirect only, or analytics, custom aliases, expiry, accounts? Hypothetical agreed scope: anonymous creation, custom aliases allowed, redirects dominate, links never expire, click counts approximate and delayed.

Numbers (hypothetical): 100M new URLs/month ≈ 39 writes/s average, say 200/s peak. Reads at 100:1 give ≈ 3,900/s average, 20,000/s peak. At 500 bytes per mapping, five years is 100M × 60 × 500 B = 3 TB before replication — trivially one well-indexed database with replicas, plus a cache for hot links. The clarification, not cleverness, revealed that this is a caching and key-generation exercise, not a sharding exercise. Had analytics required exact per-click, per-country, per-second counts, the design would instead centre on an event pipeline and columnar store.

Architecture implied by that scope:

```text
client -> CDN/LB -> API (stateless) -> cache (hot code -> URL)
                              | miss
                              v
                        primary DB (code PK, long_url, created_at)
click events -> queue -> aggregator -> approximate counters
```

## Comparisons & trade-offs

| Question style | Example | Value | Risk |
|---|---|---|---|
| Open product | "Who is this for?" | Surfaces hidden actors | Burns time, vague answers |
| Binary fork | "Exact counts or approximate?" | Forces an architecture decision | Misses a third option |
| Proposed default | "I'll assume reads:writes = 100:1 unless you object" | Fast, shows judgement | Wrong default if unchallenged |
| Scale probe | "DAU and peak multiplier?" | Sizes every component | False precision if over-detailed |

Proposed defaults are usually best: they demonstrate a prior while giving the interviewer a cheap correction point.

## Failure modes & traps

- **Designing the bigger system**: adding chat, search, recommendations and ads to a feed prompt. Each addition dilutes depth on the graded core.
- **No non-goals**: without "no editing, no DMs, no ranking ML" the scope creeps back mid-answer.
- **Global NFRs**: "99.99% available, strongly consistent" for every path, including analytics, forces expensive machinery where staleness was free.
- **Interrogation mode**: fifteen questions with no proposals reads as stalling. Ask, propose, record, move on.
- **Forgetting abuse and admin actors**: rate limiting, spam, takedown and support tooling are functional requirements in real systems; at least name them.

## Interview follow-ups

**Q: The interviewer says "assume scale is huge." What do you do?**
A: Pin a number anyway: "I'll design for 100M DAU and 50k peak read QPS, and note where it breaks at 10x." A stated assumption is designable; "huge" is not.

**Q: How do you decide which features are core?**
A: The minimum journey that delivers the product's value end to end — for a ride-hailing app: request, match, trip, pay. Everything else is a named extension.

**Q: Functional or non-functional: "users must not see a seat sold twice"?**
A: It is a correctness invariant, best treated as an NFR (consistency) on the booking operation, driving locking or serialisable transactions.

**Q: What if requirements conflict, e.g. global strong consistency and 50 ms writes?**
A: Surface the physics: cross-region round trips are 70–150 ms, so both cannot hold. Ask which yields, per operation.

**Q: How much clarification is too much?**
A: Past about five minutes, or once answers stop changing the architecture, switch to stated assumptions.

## Cheat sheet

- Functional = behaviour per actor; NFR = measurable quality per operation.
- Five buckets: actors, scope/non-goals, scale, quality targets, constraints.
- avg QPS = DAU × actions/day ÷ 86,400; peak = avg × 2–5 (events 10+).
- Consistency, latency, availability are per-operation, never global slogans.
- Propose defaults; record agreed scope visibly; revisit when a twist arrives.

---
title: Assumptions, constraints and out-of-scope narration
group: 1 · Interview method & communication
order: 3
---
# Assumptions, constraints and out-of-scope narration

> 1.1 Framing the problem · Priority P0

## Definition

An **assumption** is a value or behaviour you adopt without confirmation so design can proceed ("peak is 3x average"). A **constraint** is a bound you may not violate ("data must stay in the EU", "existing Postgres, no new datastore this quarter"). **Out of scope** is an explicit exclusion ("no payments, no search ranking, no admin console"). Narrating all three aloud turns private guesses into shared, correctable premises.

## Intuition

Every design rests on premises; the only choice is whether they are visible. A silent assumption that reads dominate produces a cache-heavy design that collapses if the interviewer intended a write-heavy logging system — and the failure looks like bad engineering rather than a mismatched premise. Stated assumptions fail gracefully: the interviewer corrects one number and the rest of the reasoning survives.

Think of the opening minutes as negotiating a contract for the next forty: what will be built, at what scale, under what limits, and what will deliberately not be built.

## Diagram

```text
Interview prompt
      |
      v
+-------------------+     +--------------------+
| Assumption ledger |---->| Design decisions   |
| DAU, peak, ratio  |     | sized from ledger  |
+-------------------+     +---------+----------+
      |                             |
      v                             v
 Constraints (hard)          Breakpoints stated:
 EU data, budget, stack      "breaks at 10x because..."
      |
      v
 Out of scope: named non-goals, revisit on twist
```

## How it works / Formal theory

Keep a visible assumption ledger with four columns:

```text
# | assumption / constraint / exclusion | value | if wrong, what changes
1 | DAU                                 | 20M   | QPS scales linearly; cache sizing
2 | read:write                          | 50:1  | fan-out-on-write becomes viable
3 | peak factor                         | 3x    | headroom, autoscaling thresholds
4 | consistency, follower counts        | eventual, 60s | counters can be async
5 | OUT: payments, DMs, ML ranking      | —     | separate systems, named only
```

Classify each premise by reversibility. Cheap-to-change assumptions (cache TTL, instance size) need no discussion. Expensive ones (partition key, consistency model, single vs multi-region) deserve an explicit check because reversing them later means re-architecture.

Sensitivity-check the decisive numbers:

```text
design_point_QPS = avg_QPS x peak_factor
headroom         = provisioned_capacity / peak_QPS     (target 1.5-2x)
breakpoint       = value where current design saturates (state it)
```

Saying "this holds to about 80k QPS; beyond that the primary's write throughput is the wall" converts an assumption into a scaling roadmap.

Constraints deserve the same precision as requirements. "Low budget" is weak; "under roughly $0.50 per 1,000 requests at peak" can be checked against instance and egress prices. Regulatory constraints (GDPR data residency, PCI scope, retention/deletion duties) often decide region topology before any performance discussion.

## Worked example (hypothetical)

Prompt: "Design a chat application." Ledger (hypothetical): 10M DAU; 1:1 and small-group chat in scope; channels/broadcast, voice/video, and end-to-end encryption out of scope; message delivery p99 < 1 s when both parties online; history retained 1 year; ordering guaranteed within a conversation, not across conversations.

Maths: 10M users × 40 messages/day = 400M messages/day ≈ 4,600 writes/s average, ≈14,000/s peak. At 200 bytes stored per message plus indexes, ≈80 GB/day, ≈29 TB/year before replication. Those numbers justify a partitioned log-structured store keyed by conversation ID, and they show why excluding broadcast channels matters: a 1M-subscriber channel turns one write into 1M deliveries, a different system entirely.

```text
client --WebSocket--> gateway --publish--> per-conversation log/queue
                                            |-> online recipient gateway
                                            |-> push service (offline)
                                            |-> history store (partitioned)
```

If the interviewer then says "actually, add 100k-member channels," the ledger shows exactly which premise broke and which component must change (fan-out), instead of invalidating the whole diagram.

## Comparisons & trade-offs

| Practice | Benefit | Cost / risk |
|---|---|---|
| State assumption, proceed | Momentum, correctable | May build on a wrong premise briefly |
| Ask and wait | Certainty | Slow; interviewer may have no answer |
| Sensitivity range ("10–50M DAU") | Design robust across range | More complex capacity story |
| Explicit non-goals | Prevents scope creep | Can look like avoiding hard parts if overused |
| Constraint as budget number | Checkable trade-offs | Needs rough price knowledge |

## Failure modes & traps

- **Assumption avalanche**: twenty premises before any design; nobody can track them. Cap the ledger near eight items, revisit as needed.
- **Hedging everything**: "it depends" without a default reads as indecision. Commit, then note the flip condition.
- **Excluding the hard part**: declaring fan-out or consistency out of scope in a feed/booking prompt removes the graded core.
- **Treating constraints as preferences**: data-residency or exactly-once payment constraints are not tradeable for latency.
- **Never revisiting**: when a follow-up twist changes scale, update the ledger visibly rather than silently redesigning.

## Interview follow-ups

**Q: Interviewer won't give numbers. Now what?**
A: Propose a plausible tier (e.g. 10M DAU, 3x peak), design to it, and state breakpoints at 0.1x and 10x.

**Q: Which assumptions are most dangerous?**
A: Partition key, consistency model, read:write ratio and data-residency — all expensive to reverse after data exists.

**Q: How do you handle a constraint you think is wrong?**
A: Design within it, quantify its cost ("EU-only adds ~80 ms for US users"), and offer the alternative as a priced option.

**Q: What belongs out of scope by default?**
A: Auth internals, admin tooling, ML ranking, billing — name them, sketch the interface, spend depth on the core.

**Q: Assumption proven wrong mid-interview?**
A: Acknowledge, update the ledger, trace which components change and which survive; that trace is the skill being tested.

## Cheat sheet

- Ledger columns: premise, value, consequence if wrong.
- Check expensive-to-reverse premises; default the rest.
- State breakpoints: "holds to ~80k QPS, then X saturates."
- Constraints as numbers (budget/request, residency, RPO) beat adjectives.
- Non-goals protect depth; never exclude the prompt's crux.

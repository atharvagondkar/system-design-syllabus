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

## Deep dive — derivations, edge cases and decision rules

### Pricing an assumption by its blast radius

Not all premises deserve equal airtime; price each by sensitivity multiplied by reversal cost. If capacity $C$ depends on inputs $x_1, \dots, x_m$, the elasticity $\partial \ln C / \partial \ln x_i$ says how much a proportional error in $x_i$ moves the design. QPS is unit-elastic in DAU, actions per day, and peak factor alike, so a $3\times$ miss in any one is a $3\times$ miss overall, and independent misses compound multiplicatively rather than averaging out. Reversal cost is the second axis: a cache TTL is a config change, a partition key is a data migration, and a consistency model is a rewrite of every client that learned to tolerate staleness. Spend clarification minutes where elasticity and reversal cost are jointly high, state defaults elsewhere, and write the flip condition beside each default so a later correction is a substitution, not a collapse.

$$
C_{\text{provisioned}} = C_{\text{peak}} \times h, \qquad
\text{utilisation at peak} = \frac{1}{h}, \qquad
Q_{\text{break}} = \frac{C_{\text{provisioned}}}{\text{cost per request}}
$$

With headroom factor $h = 2$, peak utilisation is $50\%$, which is not waste: queueing delay grows roughly as $1/(1-\rho)$ in utilisation $\rho$, so running at $\rho = 0.9$ multiplies waiting about tenfold versus an unloaded server, while $\rho = 0.5$ only doubles it. Headroom is therefore a latency purchase, and its size should be argued from the p99 target, not from thrift.

### Second worked example and sensitivity (hypothetical)

Hypothetical assumption ledger for a food-delivery tracker: 2M DAU, one order per user per week, rider location ping every 5 seconds during a 35-minute delivery, history kept 90 days. Orders average $2\text{M}/7 \approx 286{,}000$ per day; concurrent deliveries at a dinner peak might reach $60{,}000$, generating $60{,}000/5 = 12{,}000$ location writes/s — dwarfing order writes by two orders of magnitude, so the ledger reveals that telemetry, not ordering, sizes the write path. Sensitivity: pinging every second instead of every five multiplies ingest to $60{,}000$ writes/s and storage fivefold, while customer-visible smoothness barely changes if the client interpolates; pinging every 15 seconds cuts ingest to $4{,}000$/s but makes the map visibly jumpy. Retention is the other lever: 90 days of pings at 100 bytes each is $12{,}000 \times 86400 \times 90 \times 100$ bytes $\approx 9.3$ TB before replication, whereas keeping only the final route polyline per order shrinks history to gigabytes. Stating those two premises aloud, with their multipliers, is worth more than any component choice that follows.

### Edge cases and failure analysis

Assumptions fail in patterned ways. Anchoring on a launch-day number ignores growth compounding: $5\%$ monthly growth is $1.8\times$ in a year, quietly consuming all headroom. Averages hide correlation, as when a marketing push, payday, and a sporting final land in the same hour and the peak factor triples. Constraints get misclassified as preferences, most dangerously data-residency and deletion duties, which cannot be traded for latency after data has been copied to the wrong jurisdiction. Out-of-scope declarations fail when the excluded feature shares state with the core: excluding refunds from a payments design is fine, but excluding them while designing the ledger schema is not, because reversing entries must be representable from day one. The meta-failure is a ledger nobody updates; a stale assumption repeated confidently is worse than an admitted unknown, because downstream decisions inherit it silently.

### Decision rules and thresholds

Cap the spoken ledger near eight items, ordered by blast radius. For each, give value, unit, and the consequence of a $10\times$ error in one breath. Treat any premise whose reversal requires migrating stored data, renegotiating a client contract, or moving data across a legal boundary as a constraint to confirm, not a default to assume. Set headroom from queueing: $h \ge 2$ when p99 matters, $h \approx 1.3$ acceptable for batch work that can lag. Name a breakpoint for the whole design — the QPS, partition size, or retention at which the first component saturates — and revisit the ledger explicitly whenever a twist changes any input by more than about $2\times$.

### Sources

- AWS Prescriptive Guidance, Architectural decision record process: https://docs.aws.amazon.com/prescriptive-guidance/latest/architectural-decision-records/adr-process.html
- Google, Site Reliability Engineering, Production Services Best Practices (N+2 capacity): https://sre.google/sre-book/service-best-practices/

## Cheat sheet

- Ledger columns: premise, value, consequence if wrong.
- Check expensive-to-reverse premises; default the rest.
- State breakpoints: "holds to ~80k QPS, then X saturates."
- Constraints as numbers (budget/request, residency, RPO) beat adjectives.
- Non-goals protect depth; never exclude the prompt's crux.

---
title: Deep-dive selection and time management (45/60 min)
group: 1 · Interview method & communication
order: 12
---
# Deep-dive selection and time management (45/60 min)

> 1.3 Architecture narration & deep dives · Priority P0

## Definition

Deep-dive selection is choosing which one or two sub-problems receive detailed treatment (mechanisms, maths, failure modes) after the high-level design, and time management is budgeting the fixed interview duration across requirements, estimation, HLD, deep dive and wrap-up so no phase silently consumes the rest.

## Intuition

Interviews are graded on demonstrated depth somewhere, not uniform shallowness everywhere. The common failure is spending 35 of 45 minutes perfecting the diagram and reaching the crux with no time to solve it. A visible budget, checked at phase boundaries, converts time from an ambush into a managed resource — and inviting the interviewer to choose the deep dive aligns your depth with their rubric.

## Diagram

```text
0        5        15        30        40       45-60 min
| Clarify | Estimate| High-level| Deep dive | Fail/ | Summary
| scope   | QPS/size| design    | (hard part)| scale |
+---------+---------+-----------+-----------+-------+--------+
 Checkpoints: if behind, cut breadth, never the summary.
```

## How it works / Formal theory

A workable budget:

```text
phase                45 min    60 min    exit criterion
requirements/NFRs      5         7      scope + numbers written down
estimation + API       5         7      QPS/storage, endpoints, data model
high-level design     10        13      read+write traced end to end
deep dive(s)          20        26      crux solved with maths + failures
wrap-up / scaling      5         7      bottlenecks, 10x, summary
```

Rules that keep the budget real:

```text
- Announce transitions: "HLD is up; I'd like to deep-dive fan-out next."
- Offer a menu: "I can go deep on X (crux) or Y (consistency) — your pick?"
- Park tangents explicitly: note them, promise return if time remains.
- At 75% time, start converging: no new components after that point.
- Reserve final minutes: an unfinished deep dive plus no summary scores
  worse than a finished one with a scaling roadmap.
```

Deep-dive candidates ranked by expected value: the prompt's crux first, then the component your numbers show saturating first, then consistency/failure behaviour of the core write path. A deep dive must contain mechanism (how it works), maths (rates, sizes, latencies), trade-off (alternative rejected), and failure mode (what breaks, detection, mitigation). Missing any one makes it a description, not a dive.

If the interviewer interrupts with questions, treat them as steering signals, not derailments: answer crisply, note elapsed time, and re-anchor ("that touches the fan-out dive — shall I go there now?").

## Worked example (hypothetical)

Hypothetical 45-minute feed-design interview, minute by minute. 0–5: scope (post, follow, timeline; no DMs/ranking ML), 100M DAU, read:write 400:1. 5–10: estimation (230k read QPS avg), API (`GET /timeline` cursor), data model (posts, follows, timeline entries). 10–20: HLD traced — post write path with fan-out queue, timeline read from cache/store, celebrity exception noted. 20–40: deep dive fan-out hybrid: push cost maths (580 posts/s × 200 followers), pull merge cost, threshold for mega-accounts, cache invalidation, failure of fan-out workers (lag, replay). 40–45: scaling (10x reads → more cache/replicas; 10x writes → partition fan-out by author), summary.

Contrast the failure version: requirements debated to minute 12, estimation skipped, diagram redrawn twice, fan-out mentioned at minute 41. Same knowledge, far lower score — allocation, not ability, differed.

```text
time: 0    5    10        20                 40   45
      |req |est |  HLD    |   deep dive      |wrap|
      checkpoints at 10 (numbers done?) and 30 (dive half done?)
```

## Comparisons & trade-offs

| Habit | Benefit | Risk |
|---|---|---|
| Fixed phase budget | Guarantees deep-dive time | Rigidity if interviewer steers elsewhere |
| Menu of deep dives | Aligns with rubric | Looks indecisive if menu is vague |
| Parking lot for tangents | Protects main thread | Parked items may be graded points |
| Early convergence at 75% | Finished answer, summary | Less depth if estimate was pessimistic |

## Failure modes & traps

- **Perfectionist HLD**: redrawing boxes instead of tracing flows; the diagram is a means.
- **Two half deep dives**: splitting time across three topics yields no demonstrated depth.
- **Ignoring steering**: continuing your plan while the interviewer probes elsewhere.
- **No wrap-up**: running out mid-sentence forfeits the summary where senior signals (bottlenecks, trade-offs) are cheapest to show.
- **Silent time drift**: never glancing at the clock; set mental checkpoints at phase boundaries.

## Interview follow-ups

**Q: Interviewer spends 15 minutes on requirements. Adjust how?**
A: Compress estimation into the HLD narration and protect one deep dive; drop the second dive and say so.

**Q: Deep dive finishes early — now what?**
A: Offer the runner-up topic or failure/scaling analysis; never pad the finished dive.

**Q: How do you choose between two cruxes?**
A: Tighter physics first; mention the other as next, letting the interviewer override.

**Q: Stuck mid-deep-dive?**
A: State the sub-problem precisely, enumerate options with costs, pick one provisionally — structured partial progress beats silence.

**Q: 60-minute variant differences?**
A: Same proportions; second deep dive or deeper failure analysis, not longer requirements.

## Deeper mechanics

Calibration comes from rehearsing with a timer and reviewing where minutes actually went; most candidates discover their requirements phase expands because every answer spawns another question. A practical guardrail is a written phase checklist on the board corner with target clock times, ticked off as phases complete — visible to the interviewer, it also signals structure. If a phase overruns, borrow explicitly from the second deep dive, never from wrap-up, because the summary is where bottlenecks, trade-offs and scaling steps are cheapest to demonstrate. Another guardrail is depth budgeting inside the deep dive itself: mechanism first, then maths, then failure modes, then alternatives. Candidates who start with alternatives often run out of time before showing the chosen mechanism works. Conversely, if the interviewer is clearly engaged in a topic beyond its budget, follow the energy — rubrics reward demonstrated depth where the interviewer probes, and rigidly abandoning a live thread to obey a self-imposed clock is its own error. The budget serves the conversation, not the reverse.

## Deep dive — derivations, edge cases and decision rules

Time allocation can be modelled as constrained optimisation. You have a fixed budget $T$ (45 or 60 minutes) and phases whose marginal scoring value diminishes: the first five minutes of requirements clarification prevent designing the wrong system, while the fifteenth minute of diagram polishing adds almost nothing. Deep-dive depth behaves oppositely — value is convex at first, because mechanism plus maths plus failure mode must all appear before the interviewer can credit depth; a dive stopped at mechanism alone scores little more than a mention. Formally, if phase $i$ receives $t_i$ minutes and yields score $v_i(t_i)$, you maximise $\sum_i v_i(t_i)$ subject to $\sum_i t_i = T$, and the optimum equalises marginal value $\frac{dv_i}{dt_i}$ across phases. In practice that means protecting the dive until its four components are complete, then stopping, rather than spreading minutes evenly.

$$ \max \sum_i v_i(t_i) \quad \text{subject to} \quad \sum_i t_i = T, \qquad \frac{dv_i}{dt_i} = \lambda \ \text{at the optimum} $$

Selection of the dive itself is an expected-value calculation. Score each candidate topic by three factors: centrality to the prompt (would the system fail its purpose without it?), tightness of physics (does a number force a non-obvious design, as with fan-out or hot partitions?), and your own fluency (can you produce maths and failure modes without stalling?). A useful heuristic is multiplicative, $\text{EV} \approx C \times P \times F$ with each factor in $[0,1]$: a central topic you cannot execute, or a fluent topic nobody asked about, both collapse toward zero. Interviewer steering updates the estimate live — a follow-up question about consistency is evidence that $C$ for that topic is higher than you assumed, and reallocating is rational, not weak.

**Second worked example (hypothetical).** Suppose a hypothetical 45-minute interview for a ride-hailing matching service. Candidate dives: geospatial indexing of drivers, surge pricing computation, and trip-state consistency. Centrality is highest for geospatial matching; physics is tightest there too, because a city with 50,000 available drivers updating location every 4 seconds generates 12,500 writes/s into the index, and a match query scanning a 2 km radius must return in under 200 ms. Pricing is fluent territory but peripheral; trip state is central yet mostly standard state-machine discipline. Scoring roughly: geospatial $0.9 \times 0.9 \times 0.8 = 0.65$, trip state $0.8 \times 0.5 \times 0.9 = 0.36$, pricing $0.4 \times 0.4 \times 0.9 = 0.14$. The menu offered aloud is therefore geospatial first, trip state second. Sensitivity: if the interviewer spends the requirements phase probing double-booking and cancellation semantics, centrality of trip state rises toward 1.0 and its EV approaches 0.45 — still second, but close enough that a split of 15 minutes geospatial and 8 minutes trip state beats 23 minutes on geospatial alone, because the marginal value of the dive's fourth component is lower than the first components of a second dive the interviewer clearly cares about.

Edge cases are mostly about clocks lying. A 45-minute slot often contains 40 usable minutes after introductions and candidate questions; budgeting against 45 guarantees an overrun. Whiteboard or tool friction — a lagging shared canvas, a marker dying — taxes the diagram phase specifically, so narration should be able to continue while drawing stalls. The cruellest case is discovering at minute 30 that the prompt's crux is something else entirely; the correct move is to name the pivot, salvage reusable pieces (estimation, data model), and spend remaining time on the real crux at reduced breadth rather than finishing a polished answer to the wrong question. Conversely, an interviewer who keeps interrupting with detail questions may be running their own deep dive; fighting to return to your agenda wastes the very signal being collected.

Decision rules: set checkpoints at one-quarter, one-half, and three-quarters of elapsed time, each with an exit criterion rather than a hope. If requirements exceed roughly 15% of $T$, compress estimation into narration and drop the second dive, announcing the cut. Never borrow from the final summary; borrow from breadth. Start no new component after 75% elapsed. If two dives are within about 20% EV of each other, offer the menu and let the interviewer choose — the information gained about their rubric is worth more than the small EV difference. And rehearse with a timer, because unmeasured practice systematically overestimates how much fits.

### Sources

- Google, *Site Reliability Engineering*, chapter on simplicity: https://sre.google/sre-book/simplicity/
- Amazon Web Services, Well-Architected Framework: https://docs.aws.amazon.com/wellarchitected/latest/framework/welcome.html

## Cheat sheet

- Budget: 5 req / 5 est+API / 10 HLD / 20 dive / 5 wrap (45 min).
- Announce transitions; offer a deep-dive menu; park tangents visibly.
- Deep dive = mechanism + maths + trade-off + failure mode.
- Converge at 75% elapsed; always land the summary.
- Interviewer questions are steering — follow, then re-anchor.

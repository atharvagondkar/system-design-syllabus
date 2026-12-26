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

## Cheat sheet

- Budget: 5 req / 5 est+API / 10 HLD / 20 dive / 5 wrap (45 min).
- Announce transitions; offer a deep-dive menu; park tangents visibly.
- Deep dive = mechanism + maths + trade-off + failure mode.
- Converge at 75% elapsed; always land the summary.
- Interviewer questions are steering — follow, then re-anchor.

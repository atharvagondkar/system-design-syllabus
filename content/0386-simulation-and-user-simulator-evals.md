---
title: Simulation and user-simulator evals
group: 17 · Latest AI systems design
order: 386
---
# Simulation and user-simulator evals

## Definition
Simulation-based evaluation tests an agent against a simulated environment and, often, a simulated user: an LLM (or scripted policy) that plays the customer, patient, student or adversary, issuing messages, reacting to agent actions and pursuing a hidden goal. The environment may also be simulated — mock APIs, synthetic databases, generated tool responses — so thousands of multi-turn episodes can run without real users or production systems.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| simulated users    |     | agent in           |     | outcome +          |
|                    | --> | simulation         | --> | transcript         |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- fix, then re-simulate ----+
```

## Intuition
Real users are the ground truth but are slow, expensive and unrepeatable. A user simulator is a flight simulator: imperfect physics, but you can practise engine failures on demand, replay the same scenario across candidate agents, and generate rare-but-critical situations (angry customer, contradictory instructions, mid-task goal change) that production data contains too sparsely to measure.

## How it works / Formal theory
Design elements: (1) scenario specification — user goal, persona, known facts, hidden constraints, success criteria; (2) simulator prompt/policy, ideally a different model family from the agent to avoid collusion of style; (3) environment state and tools with deterministic state checks for scoring; (4) termination rules — goal met, turn cap, user gives up; (5) scoring — task success by state, policy violations, turns/tokens to completion, simulator-rated satisfaction as a secondary signal only.

Simulator fidelity is the central problem. LLM simulators are typically too cooperative, too articulate, too patient and too consistent: they rarely typo, misunderstand, change their minds, withhold key information, or abandon. Mitigations: persona parameters (patience, verbosity, technical level, emotional state), instruction to reveal information only when asked, sampled "friction events" (misunderstanding, interruption, new constraint mid-task), and calibration against real transcripts — compare distributions of turn counts, abandonment points and success rates between simulated and real conversations.

Validity checks: does the ranking of candidate agents in simulation match ranking on real traffic or human-rated episodes? Report rank correlation on a validation set; if simulation cannot rank known-good vs known-bad variants correctly, it cannot gate releases.

Cost maths: each episode costs agent tokens + simulator tokens across turns; a 12-turn episode might cost 30–80k tokens total. Budget by scenario importance, cache environment setup, and use smaller simulator models for bulk runs with a larger model for adversarial personas.

```
episode_cost ≈ turns * (agent_tok + simulator_tok) * blended_price
validity = rank correlation(sim scores, real-traffic scores) on known variants
```

## Worked example
Hypothetical: a telecom support agent is evaluated on 400 simulated scenarios × 3 trials: billing disputes, plan changes, outage reports, each with persona variation. Candidate A succeeds 78%, candidate B 74%, but B uses 30% fewer turns. Calibration check: simulated users abandon after ~14 turns; real users abandon after ~7 — simulator patience is halved and re-run; A's success falls to 69% (it asks too many clarifying questions), B holds at 73%. The ranking flips, and B ships. Simulation also surfaces a failure real traffic had hidden: when users change their goal mid-task ("actually, cancel instead"), both agents continue the original task 40% of the time; a goal-tracking fix is added and the scenario class becomes a permanent regression suite.

Scenario libraries should be versioned like datasets: each scenario carries goal, persona parameters, environment seed and success checks, and changes are reviewed because editing a scenario moves the metric. Maintain a difficulty ladder — cooperative users, then friction personas, then adversarial ones — and report success by rung; a candidate that only improves on cooperative users has not improved robustness. Also rotate held-out scenarios that prompt authors never see, since tuning against a fixed simulator cast overfits to its phrasing and patience profile just as surely as tuning against a fixed golden set.

## Comparisons & trade-offs
| Approach | Realism | Repeatability | Cost/episode | Best for |
|---|---|---|---|---|
| Scripted user turns | Low | Perfect | Low | Regression, exact flows |
| LLM user simulator | Medium | Seeded sampling | Medium | Multi-turn, persona variety |
| Human role-players | High | Low | High | Calibration, edge discovery |
| Real traffic A/B | Highest | None | Risk to users | Final validation |
| Recorded transcript replay | Medium | High | Low | Single-turn response quality |

## Failure modes & traps
- Simulator sycophancy: the simulated user accepts wrong answers happily, inflating success.
- Same-family collusion: simulator and agent share phrasing and assumptions, hiding comprehension failures.
- Goal leakage: simulator reveals hidden constraints unprompted, making tasks easier than reality.
- Scoring by simulator satisfaction instead of environment state; a charming failure scores well.
- Overfitting to simulator quirks — agents learn to please the simulator persona distribution.
- No calibration against real transcripts, so nobody knows whether simulation rankings transfer.

## Interview follow-ups
**Q: How do you validate a user simulator?** A: Compare behaviour distributions with real transcripts and check it ranks known agent variants in the same order as real-traffic metrics.
**Q: Simulator too cooperative — fixes?** A: Persona friction parameters, information withholding, abandonment modelling, adversarial personas, different model family.
**Q: When is simulation better than shadow traffic?** A: Multi-turn tasks where candidate actions change the conversation; shadow cannot branch. Simulation also covers rare dangerous scenarios safely.
**Q: How do you score simulated episodes?** A: Deterministic state/policy checks primary; turns, cost and simulator rating secondary.
**Q: Cost control?** A: Smaller simulator models, scenario prioritisation by risk, turn caps, caching, and reserving large-model personas for adversarial suites.

## Deep dive — derivations, edge cases and decision rules

### Simulator bias does not average away

Let true success for agent $a$ be $p_a$, and simulated success be $\hat p_a=p_a+b_a+\varepsilon_a$, where $b_a$ is simulator-induced bias for that agent's style and $\varepsilon_a$ is sampling noise. Increasing episodes shrinks $\varepsilon_a$ but leaves $b_a$ untouched. Ranking two agents is valid only when $|b_A-b_B|$ is smaller than the true gap $|p_A-p_B|$, or when bias is shared and cancels. A cooperative simulator may especially reward agents that ask many clarifying questions, because simulated users answer patiently, whereas real users abandon. Episode cost also branches with turns. If each turn adds agent and simulator context, and both sides re-read growing history, token use grows faster than turn count. With average incremental context $g$ per turn over $T$ turns, a simple model is

$$
C(T)\approx c_0T+g\frac{T(T-1)}{2},
$$

so doubling conversation length can quadruple the history component. Turn caps are therefore statistical and economic controls: they censor long episodes, which must be reported as abandonment or timeout rather than quietly excluded.

### Tutoring simulator with impatient learners

Consider a hypothetical mathematics tutor evaluated against simulated learners who hold misconceptions, such as adding fractions by adding denominators. The team runs 300 scenarios with four trials each. Candidate A reaches the correct final answer in $76\%$ of episodes, Candidate B in $72\%$, but A averages 16 turns and B averages 10. Calibration against real sessions shows learners disengage after about 9 turns when confused, while the simulator persists for 18. Adding an abandonment hazard after turn 8, where each extra turn carries $12\%$ dropout risk, changes effective success. Approximating survival to completion, A's long episodes are heavily censored and effective success falls to about $58\%$, while B falls to $66\%$. Sensitivity to hazard matters: at $6\%$ per extra turn, A and B are nearly tied; at $18\%$, B leads by more than twelve points. The ranking is thus a claim about learner patience, not only pedagogy. Cost follows the same curve. If history growth makes a 16-turn episode cost USD 0.11 and a 10-turn episode USD 0.05, then 1,200 episodes cost USD 132 versus USD 60 per candidate, before judging. Spending the savings on misconception-diverse scenarios buys more validity than repeating identical cooperative learners.

### Fidelity failures to probe

Simulators may reveal the hidden goal in their first message, turning diagnosis into instruction following. They may accept a wrong explanation if it sounds confident, especially when simulator and tutor share model family. Persona prompts can collapse into stereotypes, overrepresenting articulate users and underrepresenting terse, multilingual or distressed ones. Environment state may be too clean: no missing homework image, no contradictory prior answer, no interruption. Scoring by final answer alone misses whether the tutor did the work for the learner, violating the pedagogical objective while raising success. Held-out misconceptions are essential because tuning against a fixed cast teaches phrasing that placates those simulated learners. Validity evidence should include turn-count distributions, abandonment points, misconception repair rates and ranking agreement on human-rated episodes.

### Simulation governance rules

- If simulated turn counts exceed real-session medians by over $30\%$, then recalibrate patience before ranking candidates.
- If a candidate wins only under cooperative personas, then block release claims about robustness.
- If episode timeouts exceed $10\%$, then report them as failures in the headline metric.
- If simulator and agent share a model family, then require a cross-family replication for consequential decisions.
- If rank correlation with human-rated episodes falls below $0.70$, then use simulation for bug discovery, not gating.

Scenario libraries need the same version discipline as datasets. Editing a persona's patience or hidden goal changes task difficulty, so score movements after such edits are not agent improvements. Keep frozen validation scenarios for trend measurement and a rotating discovery set for new failure modes, with separate reporting for each.

### Sources
- [SOTOPIA: Interactive Evaluation for Social Intelligence in Language Agents](https://arxiv.org/abs/2310.11667)
- [τ-bench: A Benchmark for Tool-Agent-User Interaction in Real-World Domains](https://arxiv.org/abs/2406.12045)

## Cheat sheet
- Simulation = simulated user + environment for repeatable multi-turn evals.
- Fidelity risks: too cooperative, articulate, patient; add friction and withholding.
- Calibrate against real transcripts; validate ranking transfer before gating.
- Score by state and policy, not simulator happiness.
- Use for rare/dangerous scenarios and pre-release ranking; confirm with real traffic.

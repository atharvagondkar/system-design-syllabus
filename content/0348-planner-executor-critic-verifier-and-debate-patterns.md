---
title: Planner–executor, critic/verifier and debate patterns
group: 17 · Latest AI systems design
order: 348
---
# Planner–executor, critic/verifier and debate patterns

> 17.2 Multi-agent systems design · Priority P1

## Definition

Three composable reasoning patterns. **Planner–executor** separates deciding *what to do* (a plan: ordered steps with dependencies) from *doing it* (executing steps, often with tools), so the plan can be inspected, revised, or approved before execution. **Critic/verifier** adds a second pass — a model, a set of checks, or executable tests — that evaluates a draft or result against criteria and triggers revision. **Debate** runs multiple agents arguing different positions over rounds, with a judge (or majority vote) selecting the outcome. All three trade extra model calls for reliability on tasks where a single pass is error-prone.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| planner            | --> | executor + tools   | --> | critic/verifier    |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- revise or accept ----+
```

## Intuition

Humans separate these roles for a reason: the person who wrote the code is blind to its bugs, and a plan reviewed before execution is cheaper than a mess cleaned up after. The catch is that an LLM critic shares the generator's blind spots — same training, similar failure modes — so verification only adds real signal when it uses different information: executed tests, retrieved sources, formal checks, a different model family, or a rubric decomposed into independently checkable claims. Debate similarly helps when agents genuinely explore different solution paths; if they converge instantly, you paid several times for one opinion.

## How it works

**Planner–executor.** The planner emits a structured plan (steps, dependencies, expected outputs, tools). Executors run steps — sequentially, or in parallel where the dependency graph allows — and report results; on failure, the planner replans from the current state rather than restarting. Variants: plan-and-solve (plan once, execute all), ReAct (interleave reasoning and acting, no upfront plan), and plan-then-ReAct per step. Planning pays when steps are expensive, irreversible, or need approval; it wastes tokens when the task is short or the environment is so dynamic the plan is obsolete after step one.

**Critic/verifier.** The generator produces a candidate; the verifier scores it against a rubric or runs checks; below threshold, the generator revises with the critique. Loop at most k times, then escalate or return best-so-far. Verification strength, weakest to strongest: same-model self-critique; different model as judge; rubric-decomposed claim checking; tool-grounded checks (tests pass, SQL executes, citations resolve, numbers recompute).

**Debate.** n agents produce independent answers, then critique each other's over r rounds, then a judge picks or synthesises. Cost scales as roughly n × r model calls. It shows gains on reasoning benchmarks, but for production the cheaper cousin — self-consistency (sample k answers, majority vote) — often captures much of the benefit without inter-agent persuasion dynamics, where a confident wrong agent can talk others out of correct answers.

```
plan = planner(task); for step in topo_order(plan): result = executor(step)
draft -> verifier(draft, rubric) -> pass? ship : revise(draft, critique), max k rounds
debate cost ~ n_agents x r_rounds calls; self-consistency cost ~ k samples
```

## Worked example

Hypothetical: a code-change agent. Single pass succeeds (tests green) 55% of the time. Add a verifier that actually runs the test suite and feeds failures back for up to 3 revision rounds: suppose each round fixes half the remaining failures — success rises to roughly 55% + 22.5% + 11% ≈ 89% within three rounds, at about 2.2× average model cost because successful first attempts exit early. Contrast a same-model critic asked "is this code correct?" without running anything: it approves most drafts, including broken ones, adding cost for little gain. The lesson to state: verification grounded in execution is a different species from verification grounded in opinion. For a maths-word-problem feature, hypothetical self-consistency with k=5 samples at temperature 0.7 might lift accuracy from 78% to 86% at 5× inference cost — worth it only if the answer's value justifies it.

## Comparisons & trade-offs

| Pattern | Extra cost | Reliability mechanism | Best fit | Weakness |
|---|---|---|---|---|
| Planner–executor | Planning tokens, replans | Inspectable plan, dependency parallelism | Long, expensive, approval-gated tasks | Stale plans in dynamic environments |
| Critic (opinion) | 1–3 extra calls | Fresh-eyes review | Writing quality, rubric scoring | Shared blind spots, sycophancy |
| Verifier (grounded) | Tool/test execution | Objective pass/fail signal | Code, data, citations, calculations | Only checks what is checkable |
| Debate | n × r calls | Diverse paths + adjudication | Hard reasoning, contested judgements | Persuasion of correct agents; cost |
| Self-consistency | k samples | Majority vote over samples | Short-answer reasoning | No new information; k× cost |

## Failure modes & traps

- **Plan worship:** executing a plan whose assumptions the environment already invalidated; replan triggers must be explicit.
- **Critic sycophancy:** the judge approves fluent but wrong drafts; decompose rubrics and require evidence per criterion.
- **Revision loops that degrade:** each "improvement" round makes it worse; keep best-so-far by verifier score, cap rounds.
- **Debate groupthink or bullying:** agents converge on the most confident voice; collect independent first answers before any exchange.
- **Verifying the easy parts:** checking format while the factual core goes unchecked; aim verification at the highest-risk claims.
- **Cost without measurement:** adding a critic because it sounds rigorous, without eval showing lift per dollar.

## Interview follow-ups

**Q: When is planning worth it versus pure ReAct?** A: When steps are costly, irreversible, parallelisable, or need human approval — a plan is an inspectable artefact. For short exploratory tasks, ReAct's adaptivity wins.

**Q: Why can a critic make things worse?** A: Shared blind spots plus sycophancy: it approves wrong drafts and its revision requests can talk the generator out of correct answers. Grounded checks avoid this.

**Q: Debate or self-consistency?** A: Self-consistency first — cheaper, no persuasion dynamics. Debate when positions genuinely differ and a judge can weigh arguments, e.g. policy or design trade-offs.

**Q: How many revision rounds?** A: Cap at 2–3, exit on pass, keep best-so-far; measure marginal success per round on evals and stop where it flattens.

**Q: Who verifies the verifier?** A: Labelled eval sets for judge accuracy, agreement with human ratings, and periodic audits; a judge below human agreement thresholds gates nothing.

## Deep dive — derivations, edge cases and decision rules

### What a critic can and cannot buy, in Bayes terms

Let a draft be correct with prior probability $p$. A verifier with sensitivity $Se$ (approves correct drafts) and specificity $Sp$ (rejects incorrect ones) changes the odds after approval to

$$P(\text{correct} \mid \text{approved}) = \frac{p \cdot Se}{p \cdot Se + (1-p)(1-Sp)}$$

The uncomfortable term is $(1-Sp)$: a sycophantic critic with $Sp = 0.3$ barely moves a $p = 0.7$ draft, approving it to about 0.77 posterior, while a grounded checker with $Sp = 0.95$ lifts it above 0.98. Measuring a critic therefore means measuring specificity on known-bad drafts, not agreement rate on ordinary traffic, where most drafts are fine and any rubber stamp looks accurate.

Debate has a parallel correction. Averaging $n$ agents whose errors correlate with coefficient $\rho$ gives an effective sample size near $n_{\text{eff}} = n / (1 + (n-1)\rho)$. Five debaters at $\rho = 0.6$ — plausible for same-family models with similar prompts — behave like $5/3.4 \approx 1.5$ independent opinions. Diversity of information (different sources, tools, or model families) reduces $\rho$; extra rounds of persuasion mostly do not.

Planning cost obeys a break-even: a plan costing $C_p$ tokens pays if it prevents rework with probability above $C_p / C_{\text{rework}}$. Cheap plans for expensive executions clear this easily; elaborate plans for three-step tasks almost never do.

### Second example: analytics answers with a SQL verifier

Hypothetical: a business-analytics agent answers questions by generating SQL. Single-pass correctness is 72%. A verifier executes the query in a sandbox, checks row-count sanity, recomputes one headline number by an independent aggregation, and rejects queries touching tables outside the allowlist. On labelled bad queries it catches 85% ($Sp = 0.85$) and wrongly rejects 8% of good ones. Approved answers are then correct with probability $0.72 \times 0.92 / (0.72 \times 0.92 + 0.28 \times 0.15) \approx 94\%$. Rejected drafts get one revision round that fixes half of remaining errors, pushing end-to-end correctness toward 96% at about 1.6 times the single-pass cost, because most queries pass immediately.

Sensitivity: replace execution checks with a same-model critic asked to eyeball the SQL, and suppose specificity falls to 0.35. Approved-answer correctness drops to roughly 79% — barely above the 72% baseline — while cost still rises by the critic call. Alternatively keep the grounded verifier but let base correctness fall to 50% on a harder question mix: posterior after approval is $0.46/(0.46 + 0.075) \approx 86\%$, showing the same verifier buys less absolute safety exactly when the generator struggles, which argues for routing hard questions to a stronger generator rather than stacking critics.

### Edge cases

- **Verifier gaming:** the generator learns to produce queries that pass row-count checks while answering a subtly different question; rotate checks and audit approved answers against human labels.
- **Plan invalidation by data:** step two reveals the table was deprecated; executors need authority to trigger replanning, with the trigger condition written into the plan.
- **Debate anchoring:** showing agents each other's first answers before they commit destroys independence; collect sealed first positions.
- **Revision oscillation:** round two fixes the critic's complaint and reintroduces round one's error; keep best-so-far scored by the verifier, not the latest draft.
- **Judge position bias:** pairwise judges favour the first or longer answer; randomise order and penalise verbosity in rubrics.

### Decision rules

- If verifier specificity on seeded bad drafts is below 0.7, then do not gate releases on it; use it only as advisory feedback.
- If error correlation between debaters is plausibly above 0.5, then spend the budget on diverse retrieval or a stronger single model before adding debaters.
- If execution steps are irreversible or each costs more than about twenty times the planning call, then require an inspectable plan with approval; otherwise interleave reasoning and acting.
- If two revision rounds have not passed verification, then escalate or return best-so-far with the failing criteria named; a third identical round rarely changes the outcome.
- If marginal accuracy per extra call falls below the value of latency it adds on evals, then remove the pattern, however rigorous it feels.

### Sources

- [Plan-and-Solve Prompting (original paper)](https://arxiv.org/abs/2305.04091)
- [Improving Factuality and Reasoning through Multiagent Debate (original paper)](https://arxiv.org/abs/2305.14325)

## Cheat sheet

- Planner–executor: plan as artefact; replan on failure; parallelise independent steps.
- Verification hierarchy: self-critique < different-model judge < rubric claims < executed checks.
- Debate cost ≈ n × r calls; self-consistency ≈ k samples, often enough.
- Cap revision rounds (2–3), keep best-so-far, exit early on pass.
- Independent first answers before debate exchange.
- Justify every extra call with measured lift per dollar.

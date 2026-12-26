---
title: Agent benchmarks literacy: SWE-bench, GAIA, tau-bench, WebArena/OSWorld
group: 17 · Latest AI systems design
order: 385
---
# Agent benchmarks literacy: SWE-bench, GAIA, tau-bench, WebArena/OSWorld

## Definition
Agent benchmarks are standardised task suites with fixed environments and scoring, used to compare agents across models and harnesses. SWE-bench tests resolving real GitHub issues in code repositories, scored by unit tests. GAIA tests general assistant tasks requiring browsing, files and multi-step reasoning, scored by exact answers. tau-bench (τ-bench) tests tool-using agents in simulated retail/airline domains against policy rules and database state. WebArena and OSWorld test agents operating real websites and desktop operating systems respectively, scored by programmatic state checks.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| benchmark tasks    |     | agent under test   |     | SWE/GAIA/tau/WebAr |
|                    | --> |                    | --> | ena score          |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- contamination check ----+
```

## Intuition
A benchmark score is a claim about a task distribution, an environment, a harness and a scoring rule — change any one and the number moves. Literacy means asking, for every headline score: which subset, which harness, how many trials, what tools and time budget, and how contaminated or saturated is the suite? The same model can differ by double digits across scaffolds.

## How it works / Formal theory
SWE-bench: tasks drawn from real pull requests; the agent edits a repo, evaluation applies the golden test patch and runs FAIL_TO_PASS tests (must now pass) and PASS_TO_PASS tests (must not regress). SWE-bench Verified is a human-screened subset (500 tasks) removing broken/underspecified instances; full and Lite variants differ in size and difficulty. Scores are sensitive to the agent scaffold (search tools, test execution, retry policy) as much as the model.

GAIA: 466 questions across three difficulty levels, requiring web browsing, document/spreadsheet handling and reasoning; exact-match answers make scoring cheap but brittle to formatting. Validation vs test split: test answers are held out.

tau-bench: simulated user (an LLM) converses with the agent, which calls domain APIs; success requires final database state to match the goal and policy constraints to hold. Its pass^k metric — success on all k independent trials — exposes reliability: agents with decent pass@1 often collapse on pass^8. Domain rules (e.g. refund eligibility) make it a policy-following test, not just tool use.

WebArena: self-hosted clones of shopping, forum, CMS and GitLab-like sites; tasks scored by state checks. OSWorld: real Ubuntu VMs with desktop apps; tasks verified by scripts inspecting files/app state. Both measure grounding and long-horizon control; both are slow and flaky to run, and environment version drift changes difficulty.

Cross-cutting reading skills: check subset (Verified vs full), trials and pass^k vs pass@1, tool/time/token budgets, whether the harness is open, contamination (public tasks leak into training), and saturation (top scores approaching ceiling compress differences). Cost per task and wall-clock per task are part of the result.

```
reported_score = f(model, harness, tools, budget, subset, trials, env_version)
comparing scores with different f is meaningless
```

## Worked example
Hypothetical: a vendor claims "62% on SWE-bench" and "90% on tau-bench". Diligence finds the first is Verified with a strong proprietary scaffold, 1 trial, generous retries; the second is pass@1 on the retail domain only. Your internal reproduction with a simpler harness gets 48% Verified and pass^4 of 55% on tau-bench retail. Neither vendor number was false; both were incomparable to your deployment conditions. Decision: adopt the benchmarks as directional signals, but gate your own release on an internal suite modelled on tau-bench (state checks + policy) with pass^3 reporting, because reliability under policy is your actual product requirement.

## Comparisons & trade-offs
| Benchmark | Environment | Scoring | Strength | Weakness |
|---|---|---|---|---|
| SWE-bench | Real repos | Unit tests | Objective, realistic coding | Scaffold-sensitive, contamination |
| GAIA | Web + files | Exact answer | Broad assistant skills | Formatting brittleness, small n |
| tau-bench | Simulated APIs + user | DB state + policy | Reliability via pass^k | Simulated users differ from real |
| WebArena | Cloned websites | State checks | Realistic web tasks | Slow, env maintenance |
| OSWorld | Desktop VMs | State scripts | True computer use | Flaky, expensive to run |

## Failure modes & traps
- Quoting Verified scores as if they were full-set scores, or vice versa.
- Comparing pass@1 from one system with pass^k from another.
- Ignoring harness: retrieval, test-running and retry scaffolds can be worth more than a model upgrade.
- Contamination: public tasks and solutions in training data inflate scores, especially GAIA-style QA.
- Benchmark-driven product decisions: optimising for cloned-website tasks while your users need policy-bound API work.
- Small-n overinterpretation: on 500 tasks, ±2 points is within noise for unpaired comparisons.

## Interview follow-ups
**Q: Which benchmark best predicts a customer-support agent?** A: tau-bench-style evaluation — simulated users, API tools, policy rules, state checks, pass^k — ideally rebuilt on your own domains and policies.
**Q: Why do SWE-bench scores jump between reports for one model?** A: Scaffold, subset, trial count, tool access and test-time compute differ; the model is only one factor.
**Q: How do you use public benchmarks without being misled?** A: Directional model selection, then internal suites for release decisions; track contamination and saturation.
**Q: What does pass^k tell you that pass@1 hides?** A: Consistency. A 70% pass@1 agent can be ~10–30% pass^8 if failures are independent-ish — unusable for unattended automation.
**Q: Exact-match scoring problems?** A: Correct answers marked wrong for format; mitigate with normalisation or judge verification, accepting judge error in exchange.

## Cheat sheet
- SWE-bench = repo issue fixing, test-scored; Verified = cleaned 500-task subset.
- GAIA = browsing/file QA, exact match, 3 difficulty levels.
- tau-bench = simulated user + APIs + policy + DB state; pass^k exposes reliability.
- WebArena/OSWorld = web/desktop state-checked tasks; realistic, slow, flaky.
- Always ask: subset, harness, trials, budget, contamination, cost/task.

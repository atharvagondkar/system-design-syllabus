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

## Deep dive — derivations, edge cases and decision rules

### Scores carry binomial width and reliability exponents

A benchmark proportion $\hat p$ from $n$ tasks has standard error $\sqrt{\hat p(1-\hat p)/n}$ before harness variance is considered. On 500 tasks at $\hat p=0.60$, that is $2.19$ points, so a two-point lead between systems evaluated on different subsets is weak evidence. Paired task-level comparison narrows uncertainty when both systems attempt identical tasks, because shared difficulty cancels. Reliability metrics transform the same per-trial success probability $p$ nonlinearly. Under independent trials,

$$
\mathrm{pass}^k=p^k,\qquad \mathrm{pass@k}=1-(1-p)^k.
$$

At $p=0.80$, pass@4 is $99.8\%$ while pass$^4$ is $41\%$. Reporting one without naming it can make the same agent look near-perfect or unusable. Cost per solved task adds another denominator: if an attempt costs $c$ and succeeds with probability $p$, expected spend per success under repeated independent attempts is $c/p$. A cheaper scaffold with lower headline accuracy may dominate economically, while a costly scaffold may still win where failure harm is high. Benchmark literacy is thus partly unit conversion: subset, trials, budget and cost must be normalised before rankings mean anything.

### Choosing between two models for internal automation

Suppose a hypothetical platform team compares Model A and Model B for repository maintenance and customer-account workflows. Vendor material reports A at $64\%$ on a 500-task coding subset and B at $60\%$, but A's harness allows test execution and three repair loops, while B's allows one pass. The team reruns both under its own harness on 300 internal coding tasks: A solves $57\%$, B solves $55\%$, with discordance on $18\%$ of tasks. Paired standard error is roughly $\sqrt{0.18/300}=2.45$ points, so the two-point gap is inconclusive. On account workflows modelled after policy-bound API tasks, A has per-trial success $0.78$ and B has $0.84$. Their pass$^4$ values are $37\%$ and $50\%$ respectively, a thirteen-point reliability gap hidden if only pass@1 is quoted. Sensitivity to attempt cost reverses part of the story. If A costs USD 1.10 per coding attempt and B costs USD 0.55, expected cost per solved coding task is USD 1.93 for A versus USD 1.00 for B at internal success rates. For unattended account changes, however, failure creates manual remediation costing far more than inference, so B's reliability advantage dominates. The decision is therefore workload-specific: B for both, unless A's coding harness can be reproduced cheaply and shown to lift paired success beyond noise.

### Benchmark-specific distortions

Coding suites can reward memorised repositories or test patches that leak through issue discussion. Exact-answer assistant tasks penalise equivalent units, dates and formatting unless normalisation is generous, which then creates its own loopholes. Simulated-user benchmarks depend on simulator patience and policy interpretation; a stricter simulator can lower scores without any agent change. Web and desktop suites suffer environment drift when sites, applications or credentials change, making longitudinal comparisons fragile. Saturation compresses top systems into a narrow band where remaining tasks are ambiguous or broken, so small rank changes may reflect label noise. Contamination is hardest to exclude when tasks are public and models are opaque; freshly authored internal variants are the practical antidote.

### Reading and adoption rules

- If subset, harness, trial count or budget is unspecified, then treat a benchmark claim as marketing rather than evidence.
- If the paired interval for an internal rerun includes zero, then do not switch models on that benchmark alone.
- If automation runs unattended, then rank by pass$^k$ and harm-weighted failure cost before pass@1.
- If expected cost per solved task differs by more than $1.5\times$, then require a quality gain large enough to justify the premium.
- If public-suite gains do not transfer to fresh internal variants, then assume contamination or distribution mismatch until proven otherwise.

### Sources
- [SWE-bench: Can Language Models Resolve Real-World GitHub Issues?](https://arxiv.org/abs/2310.06770)
- [GAIA: A Benchmark for General AI Assistants](https://arxiv.org/abs/2311.12983)

## Cheat sheet
- SWE-bench = repo issue fixing, test-scored; Verified = cleaned 500-task subset.
- GAIA = browsing/file QA, exact match, 3 difficulty levels.
- tau-bench = simulated user + APIs + policy + DB state; pass^k exposes reliability.
- WebArena/OSWorld = web/desktop state-checked tasks; realistic, slow, flaky.
- Always ask: subset, harness, trials, budget, contamination, cost/task.

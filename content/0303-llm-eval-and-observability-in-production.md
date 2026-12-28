---
title: LLM eval and observability in production
group: 15 · AI/ML system design
order: 303
---
# LLM eval and observability in production

> 15.2 RAG, agents & ML platforms · Priority P1

## Definition

LLM observability captures what production models actually did — prompts, retrieved context, tool calls, outputs, latency, cost — as traces; evaluation judges whether outputs were good, offline against curated datasets and online against live traffic signals. Together they replace the missing unit tests of probabilistic systems: you cannot assert exact outputs, so you measure distributions of quality and detect regressions before users report them.

## Intuition

Shipping an LLM feature without evals is deploying without tests, and without traces is debugging without logs. The intuition: every prompt/model/retrieval change is a code change to a system whose behaviour is empirical, so it needs regression suites, canary analysis, and production sampling as standard engineering practice — scaled to the risk of the surface.

## Diagram

```
[Production traffic] --> [Traces: prompt, tokens, latency, cost]
        |  sampled judge evals + user feedback
        v
[Quality dashboards + regression alerts]
```

## How it works / Formal theory

Trace capture: per request, record model/version, prompt template version, input variables, retrieved chunk IDs, tool calls, output, token counts, latency breakdown (queue/TTFT/TPOT), cost, user feedback. Sampling and redaction policies manage volume and PII; full capture for errors and flagged interactions. Eval layers:

```
offline: golden datasets (input, expected behaviour/rubric), run on every change
  metrics: exact/structured checks, retrieval recall, LLM-as-judge scores,
  faithfulness, refusal correctness, format validity
online: sampled production traces scored by judges/rules; user signals
  (thumbs, edits, task completion, escalation) as ground-truth proxies
drift: input distribution, output length/format, judge-score trends, cost/request
judge calibration: judge vs human agreement measured; judges versioned like models
```

LLM-as-judge scales evaluation but imports judge bias (verbosity, self-preference); calibrate against human labels, use rubrics with anchored examples, and reserve human review for high-stakes slices. Release process: eval suite gate in CI, shadow deployment comparing candidate vs incumbent on live inputs, canary percentage with quality/latency/cost dashboards, automatic rollback thresholds. Feedback loops: production failures become new golden cases; user corrections become training/eval data with consent and privacy handling.

## Worked example

Hypothetical: support-answer feature, model upgrade candidate. Offline suite: 1,200 curated cases across intents, including adversarial and must-refuse slices; candidate scores +2.1 points overall but −6 on billing-dispute slice — blocked until prompt fix, then re-evaluated. Shadow: candidate answers 5% of live traffic without serving; judge comparison shows parity, latency +80 ms p95, cost −15%. Canary 5% served: task-resolution rate and thumbs-down rate within guardrails for 48 h, then ramp. Production monitoring catches a later regression: weekly judge-score trend drops after a retrieval index change; trace sampling isolates affected intent, rollback of index config restores scores. Hypothetical programme cost: judge evaluation on 1% sample of 1M daily requests = 10k judge calls/day — budget line item, cheaper than one undetected quality incident.

## Comparisons & trade-offs

| Method | Scale | Fidelity | Cost | Fits |
| --- | --- | --- | --- | --- |
| Human review | Low | Highest | High | Golden sets, high-stakes |
| LLM-as-judge | High | Good if calibrated | Medium | Regression, online sampling |
| Rule/format checks | Highest | Narrow | Low | Structured outputs, safety |
| User signals | Real traffic | Biased, sparse | Low | Outcome tracking |
| Benchmark suites (public) | Medium | Poor fit to product | Low | Model shortlisting only |

## Failure modes & traps

- **Eval set unrepresentative**: curated happy paths while production is messy; mine cases from real traces and failures.
- **Judge bias unmeasured**: verbosity-loving judge approves worse answers; calibrate vs humans, rotate/audit judges.
- **Metric gaming**: optimising judge score while user outcomes stagnate; anchor on task success.
- **Trace PII honeypot**: full prompts logged forever; redaction, retention limits, access control.
- **No slice analysis**: aggregate score hides regression on critical minority slice.
- **Changes shipped without eval**: prompt tweak "obviously better" breaking format compliance downstream.
- Alerting on every judge-score wiggle; statistical thresholds and sustained-deviation rules.

## Interview follow-ups

**Q: How do you eval a RAG change?** A: Retrieval recall@k on labelled queries plus answer faithfulness/citation checks; separate retriever from generator blame.
**Q: LLM judge reliability?** A: Rubric design, human calibration set, agreement metrics, bias checks; judges for scale, humans for truth.
**Q: Online quality drop detected — response?** A: Slice by intent/model/config version from traces, compare against recent changes, rollback candidate, add failing cases to golden set.
**Q: Cost of observability itself?** A: Sampling tiers, judge budget, storage retention; full traces for errors, sampled for success.
**Q: Eval for agents?** A: Task success, steps/cost per success, tool-error rates, intervention rate on benchmark task suites plus production traces.

## Operational notes

Sampling strategy balances insight against cost and privacy: capture full traces for errors, low-confidence outputs, and user-flagged interactions; sample successes at a rate that yields statistically useful slice sizes; and retain aggregates indefinitely while raw traces expire. Eval datasets need the same lifecycle care — versioned, deduplicated, refreshed from production failures, and split so prompt tuning does not overfit the exact cases used for release gating. Report eval results with confidence intervals where sample sizes are small, and track judge-human agreement over time so a drifting judge is caught before it blesses a regression.

## Deep dive — derivations, edge cases and decision rules

### How large must an eval be to see a regression?
For a binary quality metric with true rate $p$, the standard error from $n$ independent cases is $\sqrt{p(1-p)/n}$. Comparing two model versions on independent samples roughly doubles variance, so the detectable difference at about $95\%$ confidence is:

$$\Delta_{\min}\approx1.96\sqrt{\frac{2p(1-p)}{n}}$$

At $p=0.8$ and $n=400$ per version, $\Delta_{\min}\approx5.5$ percentage points: a suite that size cannot certify a $2$-point improvement. At $n=2{,}500$, it falls to about $2.2$ points. Paired evaluation on identical cases is more powerful because shared case difficulty cancels; McNemar-style analysis uses only discordant cases where versions disagree. If versions disagree on $12\%$ of $1{,}000$ cases, the comparison rests on roughly $120$ informative cases, not $1{,}000$. Judge noise adds another variance term. If judge labels flip with probability $e$ independently, observed differences shrink by factor $(1-2e)$; at $e=0.1$, a real $5$-point gain appears as $4$ points. Sampling production traces follows the same maths per slice, which is why rare intents need stratified oversampling rather than uniform sampling.

### A translation feature, varying slice prevalence
Imagine a hypothetical document-translation feature handling $300{,}000$ requests/day. The team samples $1\%$ for judge scoring, yielding $3{,}000$ scored traces/day, ample for overall quality. A legal-contract slice is only $0.4\%$ of traffic, however, contributing about $12$ sampled traces/day. Estimating its failure rate near $p=0.1$ gives standard error $\sqrt{0.09/12}\approx8.7$ percentage points, useless for detecting a $3$-point regression. Sensitivity to sampling design is stark: raising uniform sampling to $5\%$ gives $60$ legal traces/day and standard error $3.9$ points, while multiplying judge cost fivefold. Stratified sampling that scores $20\%$ of legal traces but $0.5\%$ of general traffic yields $240$ legal and about $1{,}494$ general traces daily, reducing legal standard error to $1.9$ points at lower total cost. If legal prevalence later rises to $2\%$ during a product launch, the same strata produce $1{,}200$ legal scores/day, so caps per slice should rebalance weekly.

### Blind spots in otherwise sound dashboards
Golden sets decay: once prompts are tuned against them repeatedly, scores measure memorisation of the suite rather than generalisation, so a held-out rotating set is essential. Judge models can prefer their own family's phrasing, longer answers, or confident tone, and a judge upgrade silently changes the metric definition. Trace sampling biased toward completed requests hides timeouts and abandonment, precisely where quality may be worst. User feedback is self-selected; angry users over-report, making thumbs-down rate a biased estimator unless calibrated against sampled review. Redaction can also destroy evaluability if it removes the numbers or names needed to check faithfulness, while retaining them creates privacy risk. Finally, offline gains may not transfer when retrieval, tools, or latency change user behaviour in production.

### Gating rules tied to evidence strength
If the confidence interval for a release metric includes a regression larger than the predeclared tolerance, then do not ship on point estimates alone. If a critical slice has fewer than $200$ scored cases in the evaluation window, then oversample that slice or block automated promotion. If judge-human agreement falls below Cohen's $\kappa=0.6$ on a fresh calibration set, then suspend judge-based gating for that rubric. If production judge scores move more than three standard errors for two consecutive windows, then page the owner and compare model, prompt, retrieval, and judge versions before tuning anything. If error or flagged traces are sampled at $100\%$ but successes below $0.1\%$, then report slice metrics with explicit denominators. If a prompt change touches refusal or safety behaviour, then require the adversarial suite to pass with zero critical failures, regardless of aggregate gain.

Cost accounting should follow the same slice logic. Judge calls, human review, and trace storage are cheapest when concentrated where uncertainty or harm is highest, rather than spread uniformly. Reporting cost per detected regression, alongside score movement, helps teams defend sampling budgets when finance asks why evaluation appears on the inference bill.

### Sources
- [OpenTelemetry documentation](https://opentelemetry.io/docs/)
- [OpenAI evaluation guide](https://platform.openai.com/docs/guides/evals)

## Cheat sheet

- Traces: model/prompt versions, context IDs, tokens, latency, cost, feedback.
- Golden datasets gate changes; slices matter more than aggregates.
- LLM judges calibrated against humans; rules for format/safety; users for outcomes.
- Shadow → canary → ramp with rollback thresholds on quality/latency/cost.
- Production failures become eval cases; drift monitored continuously.
- Redact and retain traces under privacy policy.

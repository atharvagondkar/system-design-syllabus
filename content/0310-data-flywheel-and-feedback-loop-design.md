---
title: Data flywheel and feedback-loop design
group: 15 · AI/ML system design
order: 310
---
# Data flywheel and feedback-loop design

## Definition
A data flywheel is a designed feedback loop in which product usage generates data that improves the model, whose improvement attracts more usage. Feedback-loop design is the engineering of that cycle: what events to log, how labels are derived, how quickly data reaches training, and how bias from the model's own decisions is corrected. A flywheel is not automatic; most products collect data that is unlabelled, biased, or too slow to compound, and some loops run in reverse, degrading quality as they spin.

## Intuition
Each revolution should make the next easier: better recommendations → more listening → richer taste profiles → better recommendations. But a loop that only learns from what it already shows is a hamster wheel: it spins faster while going nowhere, narrowing catalogue exposure and mistaking its own choices for user preference. The design work is keeping the loop honest — exploration, unbiased logging, and labels reflecting outcomes, not just clicks.

## Diagram

```
[Model decisions] --> [User feedback/labels] --> [Training data]
        ^  exploration + propensity logging              |
        +---------------- retrain <---------------------+
```

## How it works / Formal theory
Four stations. (1) Instrumentation: log impressions with full context — candidates considered, scores, positions, model version, and the propensity (probability) of the action taken. Without propensities, offline correction is impossible. (2) Label construction: join impressions to outcomes (click, purchase, retention, dispute) over a defined window; delayed and censored outcomes need maturity rules. (3) Training cadence: batch daily/weekly for stability, streaming updates for fast signals, validation gates before promotion. (4) Serving: the improved model changes what users see, closing the loop — and changing the data distribution, which is why step 1 logs everything.

Bias correction uses inverse propensity scoring:

```
IPS estimate = (1/N) Σ reward_i / propensity_i   for logged actions
clipped IPS caps 1/propensity to control variance
exploration: ε-greedy or Thompson sampling guarantees propensities > 0
```

Loop health metrics: label volume and freshness, coverage (fraction of catalogue/users with recent data), exploration share, and the gap between offline-estimated and online-measured gains. Cold start is where flywheels fail new entrants: an item with no data gets no impressions and hence no data; exploration slots and content-based priors break the deadlock. Privacy bounds the loop: minimisation, retention limits, and per-user deletion must propagate into training sets and, where required, models. Network-effect flywheels add a second loop: more users improve the product for other users, so data design and marketplace design merge.

Label quality is the flywheel's lubricant: implicit signals are abundant but noisy (a click can mean curiosity or misclick), explicit signals are clean but sparse and self-selected. Combining them with careful weighting, and periodically auditing labels against human judgment, keeps the loop pointed at real value. Data contracts between product and ML teams — event schemas, versioning, completeness SLAs — prevent a silent instrumentation change from poisoning training for weeks before anyone notices. The loop also needs a kill switch and a frozen fallback model: when a bad deploy starts generating corrupt feedback, stopping ingestion quickly matters more than diagnosing root cause first. Mature teams budget exploration and labelling as recurring operating costs, like infrastructure, rather than one-off project spend.

## Worked example
Hypothetical: a music app logs 500M impressions/day with position and propensity. A 2% exploration slice randomises slots among plausible tracks, yielding unbiased labels for IPS evaluation. Daily training ingests outcomes matured over 7 days for retention labels and 1 hour for skip labels — two label speeds, two models. Coverage shows 30% of new tracks receive zero impressions in week one; guaranteed exploration for new releases lifts coverage to 85% and, hypothetically, new-track save rate rises 12% because the model learns which audiences fit. Compounding is measured quarterly: model quality per unit of training data should improve, not merely data volume.

## Comparisons & trade-offs
| Loop design | Speed | Bias risk | Fits |
|---|---|---|---|
| Batch retrain, click labels | days | high (position/feedback) | stable catalogues |
| IPS logging + exploration | days | controlled | ranking/recommendation |
| Online/streaming updates | minutes | drift, instability | fraud, trending, ads |
| Human labelling loop | weeks | labeler bias, cost | safety, gold sets |
| Implicit + explicit signals | mixed | sparse explicit data | mature products |
| No loop (static model) | none | staleness | regulated/fixed tasks |

## Failure modes & traps
Training only on clicked items (survivorship) teaches the model its own taste. Propensities not logged make bias uncorrectable after the fact. Optimising the fastest label (clicks) while the business cares about retention spins the loop toward clickbait. Exploration without caps burns trust; exploration at zero fossilises the catalogue. Deletion requests that never reach training data create compliance debt. Attributing all growth to the flywheel while ignoring marketing or seasonality leads to over-investment in plumbing and under-investment in product.

## Interview follow-ups
**Q: Why log propensities if you retrain on clicks anyway?** A: To correct selection bias offline and evaluate new policies without live experiments; logged data otherwise only describes the old policy.
**Q: How much exploration?** A: Enough for statistical power on decisions you will make — often 1-5% of slots — targeted at uncertainty, with guardrails.
**Q: Loop degrading quality — diagnose.** A: Label definition, feedback narrowing (coverage/diversity), drift, proxy diverging from retention or revenue.
**Q: New users get poor recommendations?** A: Content/context priors, onboarding signals, popularity with diversity, fast session adaptation.
**Q: Streaming vs daily batch?** A: Streaming for signals decaying in minutes; batch for stable validated gains. Many systems run both.

## Deep dive — derivations, edge cases and decision rules

### Why inverse propensity weighting explodes
Offline policy evaluation reweights logged rewards by how unlikely the logged action was under the old policy. For action $a$ with propensity $\pi(a\mid x)$, the IPS estimator is unbiased when propensities are correct and positive, but its variance contains terms proportional to $1/\pi$:

$$\operatorname{Var}(\hat V_{\text{IPS}})\;\propto\;\frac{1}{N}\,\mathbb{E}\!\left[\frac{r^2}{\pi(a\mid x)}\right]$$

Actions taken with propensity $0.001$ contribute weight $1{,}000$, so a handful of lucky rewards can dominate the estimate. Clipping weights at, say, $50$ or $100$ trades bias for variance. Effective sample size makes the damage visible: $\text{ESS}=(\sum w_i)^2/\sum w_i^2$. A log of one million impressions can have ESS in the hundreds if weights are skewed, meaning offline conclusions rest on very little information. Self-normalised IPS and doubly robust estimators reduce variance by adding a reward model, but they do not create support where exploration never went. Logging propensities is therefore not bookkeeping; it determines what questions the data can answer.

### Language-learning app, varying exploration rate
Imagine a hypothetical language app choosing among exercise types to maximise seven-day retention. It logs $4$ million sessions/day. Under the current policy, a promising speaking exercise is shown to beginners with propensity $0.002$, yielding about $8{,}000$ such sessions daily but IPS weights of $500$. If rewards are binary with mean $0.3$, those rare cases dominate variance and ESS collapses. Sensitivity: raising exploration for beginners so propensity becomes $0.02$ produces $80{,}000$ sessions/day and weights of $50$, cutting the variance contribution from that action roughly tenfold. The cost is short-term: if speaking exercises initially retain $2$ points worse than the incumbent for beginners, exposing an extra $72{,}000$ sessions/day risks about $1{,}440$ retained users/day during learning. Whether that is worthwhile depends on how many future beginners benefit from knowing the true effect. If the segment is $20$ million users over a year, resolving a $1$-point retention difference is worth far more than the exploration cost; if the feature will be retired in a month, it is not.

### Loops that learn the wrong lesson
Optimising immediate clicks while retention is the goal creates a proxy loop that improves its own metric and harms the product. Delayed labels joined with too short a window mark slow converters as failures, biasing against considered purchases. Instrumentation changes silently alter event definitions, so the model learns a logging artefact as if behaviour changed. Popularity feedback narrows exposure until niche items have no data, after which the absence of data is mistaken for absence of demand. User deletion and consent withdrawal, if not propagated, leave training sets legally and ethically stale. Adversarial users can poison feedback with coordinated clicks or reviews. Finally, attribution error credits the flywheel for growth actually caused by marketing, seasonality, or a competitor's outage.

### Rules for exploration, labels, and loop health
If ESS falls below $1\%$ of logged impressions, then do not trust offline policy comparisons until exploration or clipping is fixed. If an action's propensity is below $0.005$ for a segment you intend to optimise, then either explore deliberately or exclude that action from offline claims. If label maturity requires $30$ days, then train responsiveness models on fast proxies but gate promotion on matured outcomes. If catalogue coverage drops for two consecutive retrains while engagement rises, then suspect narrowing and increase new-item exploration. If an instrumentation schema changes, then version the dataset and compare label rates before and after before training. If exploration cost exceeds the value of the decision it informs, then reduce it; exploration is purchased information, not a virtue. If poisoned or bot feedback exceeds a small threshold in any slice, then quarantine that slice from training until cleaned.

Data contracts should specify completeness, not only schema. A pipeline delivering perfectly formatted events for only $80\%$ of impressions still biases training toward whichever surfaces survived. Monitoring event volume by client version, platform, and region turns silent instrumentation loss into an alert before the next model learns from a distorted sample.

### Sources
- [Vowpal Wabbit](https://vowpalwabbit.org/)
- [Apache Kafka documentation](https://kafka.apache.org/documentation/)

## Cheat sheet
- Log impressions with candidates, scores, position, model version, propensity.
- IPS: reward/propensity, clipped; exploration guarantees propensity > 0.
- Two label speeds: fast proxies for responsiveness, matured outcomes for truth.
- Track coverage/diversity, not just volume; new items need guaranteed exposure.
- Deletion/consent propagates to training data; audit the loop quarterly.

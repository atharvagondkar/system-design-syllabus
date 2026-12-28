---
title: 'Annotation and human-review pipeline design: sampling, SLA and reviewer quality'
group: 17 · Latest AI systems design
order: 487
---
# Annotation and human-review pipeline design: sampling, SLA and reviewer quality

> 17.4 Evaluation infrastructure · Priority high

## Definition

An annotation and human-review pipeline is the system that turns human judgement into reliable labelled data and timely decisions for AI products: sampling items from production, routing them to qualified reviewers, enforcing service-level agreements (SLAs), measuring reviewer quality, and delivering labels to eval suites, training sets and live product queues. It serves two masters with different clocks — offline annotation, where accuracy matters most, and online review, where a decision is needed in minutes.

The design problem is that humans are the scarcest, slowest and most variable component in the stack. The pipeline must spend their attention only where it changes outcomes, protect them from fatigue and bias, and continuously verify that their labels deserve the trust placed in them.

## Intuition

Naive pipelines treat reviewers as a function: item in, label out. Real reviewers fatigue, drift, develop shortcuts, disagree on ambiguous rubrics, and rubber-stamp when almost everything is fine. A pipeline designed around those realities — seeded gold items, double review on samples, agreement measurement, workload caps, comparison-based tasks — produces labels you can build evals on. One designed as a simple queue produces expensive noise with a human signature.

Sampling is the other half of the intuition. You cannot review everything, so the sample design decides what you learn: stratified sampling across intents and risk tiers, oversampling rare-but-severe categories, uncertainty sampling where models disagree, and a pure random slice that keeps every estimate honest.

## How it works / Formal framework

**Architecture.** Ingestion taps production traces and applies sampling policies (random, stratified, uncertainty, risk-triggered). A routing service assigns items by skill, language, clearance and current load, with priority queues per SLA tier. The review application presents evidence-rich tasks — input, output, sources, the exact decision — preferring binary or pairwise formats, and captures structured labels plus free-text rationale. A quality service injects seeded gold items, schedules double review, computes agreement, and feeds reviewer scores back into routing. Labels flow to consumers: eval datasets, training data, live approve/reject decisions, each with provenance (reviewer, rubric version, timestamps).

**Reviewer quality.** Measure agreement with gold seeds and with peers. Cohen's kappa corrects agreement for chance:

$$\kappa = \frac{p_o - p_e}{1 - p_e}$$

where $p_o$ is observed agreement and $p_e$ is chance agreement. Track $\kappa$ per reviewer and per rubric; low values usually indict the rubric before the reviewer. Use majority vote or expert adjudication for contested items, and weight labels by reviewer reliability where downstream training consumes them.

**Capacity maths (hypothetical).** Suppose 1M AI outputs per day, with 0.5% sampled for annotation (5,000 items) plus 3,000 live-review items under a 30-minute SLA. At a hypothetical 60 seconds per item, annotation needs about 83 reviewer-hours daily; live review, arriving over 16 active hours, averages roughly 3.1 items per minute, needing about 4 concurrent reviewers at 80% utilisation — but peaks at 3x average require 12, so staffing follows peak, with overflow routing to a secondary pool. Double-reviewing 10% and seeding 5% gold adds 15% overhead, the price of trustworthy labels.

**Scaling 10x / 100x.** At 10x, automate triage harder (judges pre-label, humans verify disagreements), specialise reviewer pools by domain, and shard queues by language and risk. At 100x, human review becomes exception-handling: model judges label the bulk, humans audit samples, adjudicate disputes and own gold sets; the pipeline's job shifts from throughput to calibration and governance. SLA tiers must be re-priced honestly — a 30-minute SLA at 100x volume is a staffing organisation, not a queue setting.

## Diagram

```text
Production traces
    |
    v
Sampling: random + stratified + uncertainty
          + risk-triggered
    |
    v
Routing: skill, language, clearance, load
    |        priority queues per SLA tier
    v
Review app: evidence + binary/pairwise task
    |        structured label + rationale
    +<-- seeded gold items, double review
    v
Quality service: kappa, seed catch rate,
reviewer scores -> routing feedback
    |
    v
Consumers: eval sets, training data,
live decisions (with provenance)
```

## Worked example

Consider a hypothetical pipeline labelling AI-drafted insurance claim summaries. All figures are illustrative. Sampling combines a 0.3% random slice, all summaries above a claim-value threshold, and items where two judge models disagree. Reviewers see the claim documents beside the draft and label factual errors by type. SLAs: 1 hour for high-value claims blocking payment, 24 hours for annotation.

In the first month, seeded gold items show two reviewers catching under 60% of planted errors, with median decision times of 8 seconds — rubber-stamping under queue pressure. The team caps continuous reviewing at 45 minutes, switches borderline items to pairwise comparison against a reference summary, and rebalances load so utilisation stays under 75%. Seed catch rates rise above 90%, inter-rater $\kappa$ improves from 0.52 to 0.74 after rubric examples are added for the most-disputed category, and the resulting labels become the gold set that calibrates the judge models — which then pre-label routine items, cutting human volume by half.

## Comparisons & trade-offs

| Choice | Benefit | Cost / risk |
|---|---|---|
| Stratified + uncertainty sampling | Learning concentrated where it matters | Biased rate estimates without a random slice |
| Double review + adjudication | Reliable labels, agreement metrics | 2x cost on sampled items |
| Seeded gold items | Objective rubber-stamp detection | Seeds must stay realistic and secret |
| Pairwise review tasks | More consistent human judgement | Needs a comparison candidate |
| Judge pre-labelling | Human effort on disagreements only | Automation bias toward the pre-label |
| Tight SLA tiers | Decisions unblock the product | Peak staffing cost; fatigue risk |

| Platform layer | AWS | GCP | Azure |
|---|---|---|---|
| Task queues | SQS | Pub/Sub / Cloud Tasks | Service Bus |
| Review application | ECS / Amplify | Cloud Run | Container Apps |
| Label store | DynamoDB + S3 | Firestore + Cloud Storage | Cosmos DB + Blob Storage |
| Quality analytics | Athena | BigQuery | Synapse / Fabric |
| Identity and access | IAM / Cognito | IAM / Identity Platform | Entra ID |

## Failure modes & traps

Trap one: rubber-stamping at scale — approval queues where reviewers, facing 98% good items and throughput targets, stop reading. Detect with seeded gold, decision-time distributions and overturn-rate monitoring; fix with task design, workload caps and incentives that reward catches, not speed alone. Trap two: sampling bias — reviewing only flagged items, then reporting failure rates as if they described all traffic.

Further traps: rubrics so ambiguous that disagreement measures the rubric, not the reviewers; no provenance, so bad label batches cannot be recalled; reviewer exposure to sensitive content without access control, minimisation or wellbeing support; SLA breaches handled by silently auto-approving queued items; and labels consumed for training without reliability weighting, teaching models reviewer shortcuts. Privacy and labour practices are system requirements here, not afterthoughts.

## Interview follow-ups

**1. How do you sample items for review?**
Random slice for honest rates, stratified by intent and risk, uncertainty sampling where judges disagree, and full review above consequence thresholds.

**2. How do you know reviewers are doing a good job?**
Seeded gold catch rate, Cohen's kappa versus peers and gold, decision-time distributions, and overturn patterns — with rubric fixes when disagreement is systemic.

**3. How do you staff a 30-minute SLA?**
Model peak arrival rate and handling time, keep utilisation below roughly 80%, tier queues by risk, and plan overflow pools.

**4. Annotation versus live review in one pipeline?**
Shared sampling, routing and quality services; separate priority queues and SLAs, since accuracy and latency optimise differently.

**5. What changes at 100x volume?**
Judges label the bulk; humans audit, adjudicate and own gold sets. The pipeline becomes a calibration and governance system.

## Mastery check

- Design sampling policies with a random slice and risk triggers.
- Compute staffing for stated volume, handling time, SLA and peak factor.
- Specify reviewer-quality metrics, including kappa and seed catch rate.
- Design the review task to resist rubber-stamping.
- State 10x and 100x scaling moves and what humans stop doing.

## Sources

- Nicolas Piperno, LinkedIn article on human approval gates and rubber-stamping: https://www.linkedin.com/pulse/human-approval-gate-ai-oversight-nicolas-piperno-nbjic
- Google PAIR, People + AI Guidebook: https://pair.withgoogle.com/guidebook/
- Label Studio, data annotation platform documentation — named without URL.

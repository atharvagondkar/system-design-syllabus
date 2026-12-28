---
title: Fraud and abuse detection systems
group: 11 · Security & privacy
order: 227
---
# Fraud and abuse detection systems

## Definition

Fraud and abuse detection systems identify malicious or policy-violating behaviour — payment fraud, account takeover, fake accounts, spam, promo abuse, scraping — in time to block, challenge, or review it. Architecture combines real-time scoring on the transaction path, using rules and machine-learning models over behavioural and device signals, with offline analysis that discovers new patterns and retrains models. The governing trade-off is precision against recall under adversarial adaptation: every false positive insults a good customer, every false negative costs money, and attackers probe defences to learn their thresholds.

## Intuition

Fraud detection is a classifier operating against opponents who read its outputs. Block too visibly and attackers learn exactly which signal betrayed them; score silently and step up friction selectively, and they learn less. Base rates dominate the maths: when fraud is 0.1% of transactions, even a 99%-accurate detector flags mostly innocents, so thresholds, review queues, and customer-friction budgets are product decisions, not just model metrics.

## Diagram

```
[Transaction] --> [Signals + ML score] --> [Allow/challenge/block]
                        ^  labels: chargebacks (delayed)
                        +------------------------------------------+
```

## How it works / Formal theory

Signals layer from cheap to rich: velocity checks (accounts, cards, devices, IPs per time window), device fingerprinting and reputation, behavioural biometrics, network/graph features (shared devices, cards, addresses across accounts), and transaction context (amount, merchant, geography, time). Rules encode known attacks with instant deployability; ML models (gradient-boosted trees classically, graph and sequence models increasingly) score nuanced risk. Decisions tier by score: allow, challenge (MFA, CAPTCHA, verification), manual review, block — with the challenge tier absorbing uncertainty instead of binary errors.

```
base-rate maths: fraud 0.1%, detector 99% sensitive & specific
  → of 100k txns: ~99 fraud caught, ~999 false alarms ⇒ precision ~9%
decision tiers: allow < challenge < review < block, thresholds by cost of each error
feedback loop: chargebacks/labels arrive days–weeks later; label delay shapes training
```

Labels are delayed and biased: chargebacks arrive weeks after transactions, blocked fraud never confirms itself, and review outcomes reflect what was queued. Training must handle label delay, class imbalance, and concept drift as attackers shift tactics; champion-challenger deployment and shadow scoring validate new models before they decide. Feedback into rules and features closes the loop from offline discovery — analyst-found rings become graph features and velocity rules within days.

Operationally, review queues need prioritisation by expected loss, analyst tooling with full context, and quality sampling of auto-decisions. Metrics track fraud loss rate, false-positive rate, challenge pass rate, and review precision together, because optimising any one alone games the others. Privacy and fairness constraints bound signal collection and require explainability for adverse decisions in regulated contexts.

## Worked example

Hypothetical: a payments platform processes 1 million transactions daily with 0.08% fraud. A model with 95% recall and 0.5% false-positive rate catches 760 of 800 frauds but flags ~5,000 good transactions — precision near 13%, and blocking all flags would enrage thousands of customers daily. Tiered decisions fix the economics: top scores block, middle band gets step-up verification that good users pass at 92% and fraudsters mostly abandon, low band allows with monitoring. Fraud loss falls 80% while good-user friction touches 0.4% of transactions. The model's quality mattered less than the decision architecture around its scores.

Model governance matters as detection scales: versioned models and features, approval for threshold changes that affect customer friction, fairness testing across protected groups where decisions touch credit, employment, or housing, and explanations sufficient for adverse-action notices. Adversarial testing — red-teaming the detection system with synthetic fraud patterns — finds blind spots before organised attackers do. The long game is raising attacker cost per success above the profit per success, at which point fraud migrates to softer targets and the system has won economically, not just statistically.

## Comparisons & trade-offs

| Option | Strengths | Costs / when it loses |
|---|---|---|
| Rules engine | Instant, explainable, catches known attacks precisely | Brittle to novel tactics; rule sprawl; attackers probe thresholds |
| ML risk scoring | Nuanced patterns, scales with data, tiered decisions | Label delay/drift; explainability and fairness obligations |
| Graph/link analysis | Exposes rings sharing devices/cards/addresses | Infrastructure cost; false links from shared infrastructure (NAT, family) |
| Manual review queues | Human judgement on ambiguous high-value cases | Expensive, slow, inconsistent without tooling and sampling |

## Failure modes & traps

- Optimising model accuracy while ignoring base rates, flooding review or blocking mostly good customers.
- Binary allow/block decisions with no challenge tier to absorb score uncertainty.
- Training on labels without handling delay and selection bias, teaching the model yesterday's blocked patterns.
- Visible, specific block reasons that teach attackers exactly which signal to change.
- Velocity limits per single dimension (IP only) that distributed attackers trivially rotate around.
- Review queues without prioritisation or feedback into features, wasting analyst findings.

## Interview follow-ups

**Q1. Why does base rate dominate detector design?** At 0.1% fraud, even strong detectors produce mostly false alarms; tiered decisions and precision-aware thresholds are mandatory.

**Q2. Rules or ML?** Both: rules for known attacks with instant control, ML for nuanced scoring, graph features for rings — layered with shared signals.

**Q3. How do you handle label delay?** Train on matured labels, use proxy signals for recent data, monitor drift, and validate challengers in shadow before promotion.

**Q4. What should a blocked attacker learn?** As little as possible: generic responses and selective friction deny them a clean oracle for probing thresholds.

## Deep dive — derivations, edge cases and decision rules

**Thresholds from costs, not scores.** A fraud score is useful only through the decision it triggers, and the optimal threshold falls out of a cost matrix. Let $p$ be the calibrated probability a transaction is fraudulent, $L$ the loss if fraud succeeds, $F$ the cost of blocking a legitimate customer (lost margin, support, churn), and $c$ the cost of a challenge. Allowing costs $pL$ in expectation; blocking costs $(1-p)F$; block when $pL > (1-p)F$, i.e. when:

$$p > p^{*} = \frac{F}{L + F}$$

If $L = \$400$ (chargeback plus goods plus fees) and $F = \$25$, then $p^{*} \approx 5.9\%$ — far below the intuitive "more likely than not", because losses are asymmetric. A challenge tier inserts a third option costing roughly $c$ plus residual fraud that passes it, which dominates in a middle band of $p$ whose width grows as challenges get cheaper and more discriminating. Calibration is the hidden requirement: if the model's "0.1" actually means 2% fraud, every threshold derived from it is wrong by 5x, so reliability diagrams matter as much as AUC. Review queues obey queueing arithmetic too: if flagged volume $\lambda$ exceeds analyst capacity $\mu$, the queue grows without bound and effective decision latency becomes "never", which silently converts review into allow; prioritising by expected loss $pL$ rather than arrival order keeps the marginal reviewed case worth more than its handling cost.

**Second example (hypothetical).** A hypothetical marketplace selling gift cards processes 300,000 orders daily with 0.4% fraud — 1,200 fraudulent orders — averaging \$180 loss each, about \$216,000 daily exposure. A model flags the riskiest 2% (6,000 orders) capturing 85% of fraud (1,020 orders); precision is 17%, so blocking all flags would insult about 4,980 good customers daily. Tiering instead: block the top 0.3% (900 orders, mostly fraud), challenge the next 1.7% (5,100 orders) with verification that 90% of good users pass and 85% of fraud abandons, allow the rest. Expected fraud loss falls to roughly the uncaught 15% plus challenge leakage, about \$35,000–\$45,000 daily, with good-user hard blocks in the low hundreds. Sensitivity check: doubling fraud rate to 0.8% during a holiday attack doubles $L$-weighted exposure and, per the threshold formula, should lower $p^{*}$ and widen the challenge band; halving challenge pass discrimination (fraud abandonment 85% to 40%) roughly triples leakage through the middle tier, showing challenge quality, not model AUC, is the binding term.

**Edge cases beyond the usual list.** First-party ("friendly") fraud — genuine customers disputing genuine purchases — poisons labels because the transaction signals look legitimate. Synthetic identities are aged for months with clean behaviour before busting out, defeating velocity rules tuned for smash-and-grab. Label leakage creeps in when features accidentally encode post-transaction information, inflating offline metrics that collapse in production. Selective labels mean blocked transactions never reveal whether they were fraud, so training data systematically lacks the hardest examples. Attackers probe with small transactions to map thresholds, then strike just below them; randomised or amount-dependent thresholds blunt the oracle. Account-farming for promo abuse may involve no payment fraud at all, so payment-centric signals miss it entirely.

**Decision rules.** If loss and false-block costs are known, then set thresholds from $p^{*} = F/(L+F)$ with calibrated scores, because round-number score cutoffs ignore asymmetry. If flagged volume exceeds review capacity, then prioritise by expected loss and add a challenge tier, because an unbounded queue is an allow-all policy in disguise. If labels arrive weeks late, then train on matured cohorts and monitor drift on proxy signals, because recent data is systematically mislabelled as clean. If attackers can observe block reasons, then return generic responses, because specific reasons are free training data for the adversary.

### Sources
- [Stripe Radar: transaction risk prevention](https://docs.stripe.com/radar/transaction-risk-prevention?locale=en-GB)
- [OWASP Automated Threats to Web Applications](https://owasp.org/www-project-automated-threats-to-web-applications/)

## Cheat sheet

- Signals: velocity, device, behaviour, graph links, transaction context.
- Base-rate maths: low fraud % ⇒ precision is the binding constraint.
- Tier decisions: allow / challenge / review / block by error cost.
- Labels delayed and biased; handle drift, shadow-test challengers.
- Track fraud loss, false positives, challenge pass rate together.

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

## Cheat sheet

- Signals: velocity, device, behaviour, graph links, transaction context.
- Base-rate maths: low fraud % ⇒ precision is the binding constraint.
- Tier decisions: allow / challenge / review / block by error cost.
- Labels delayed and biased; handle drift, shadow-test challengers.
- Track fraud loss, false positives, challenge pass rate together.

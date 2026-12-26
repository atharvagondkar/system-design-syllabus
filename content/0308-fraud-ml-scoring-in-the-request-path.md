---
title: Fraud/ML scoring in the request path
group: 15 · AI/ML system design
order: 308
---
# Fraud/ML scoring in the request path

## Definition
Fraud ML scoring evaluates a transaction, login, or account action in the request path and returns a risk score plus a decision — allow, challenge, review, or block — within tens of milliseconds. Features come from the request, device signals, account history, and velocity aggregates; labels arrive late and selectively, because only some fraud is ever confirmed and blocked transactions produce no outcome. The system is adversarial: attackers probe thresholds and adapt, so model quality, feature freshness, and decision policy must evolve together.

## Intuition
A fraud model is a bouncer who must decide in a blink, knowing that turning away a good customer costs money and admitting a thief costs more. The score is a probability; the decision is economics. Because attackers learn, yesterday's pattern is a depreciating asset, and features describing behaviour over windows (velocity, novelty, mismatch) usually outlast static attributes.

## Diagram

```
[Transaction] --> [Feature fetch <10ms] --> [Model score] --> [Rules]
                                                              |
                                          allow / challenge / block
```

## How it works / Formal theory
The request path: API gateway → feature fetch (online store such as Redis/DynamoDB, p99 under 10 ms) → model inference (GBDT is common for tabular data; graph and sequence models add network signals) → rules/policy layer → decision with reason codes. Streaming pipelines (Kafka + Flink-style) maintain velocity counters: transactions per card/device/IP in 1m/1h/24h windows, distinct payees, amount z-scores versus account history.

Decision thresholds come from expected value, not from 0.5:

```
allow if P(fraud) × loss_if_fraud < margin_if_legit + friction_cost
loss $400, margin $6 -> challenge/block above P ≈ 6/406 ≈ 1.5%
report precision, recall, and approval rate together at the threshold
```

Class imbalance is extreme — fraud often 0.05-0.5% of transactions — so training uses class weighting or focal loss, and evaluation uses precision-recall AUC and recall at fixed false-positive rate, never accuracy. Labels are delayed (chargebacks 30-90 days) and censored (declined transactions never reveal truth); teams train on matured windows, treat reject inference cautiously, and add signals from disputes and account takeovers. Champion-challenger deployment with shadow scoring precedes any threshold change. Feature freshness matters: a velocity counter updated hourly misses a card-testing burst finished in minutes. Rules still matter: hard blocks for sanctioned entities, velocity caps, and step-up authentication (3-D Secure, OTP) for the grey zone convert a binary decision into priced friction.

Feature design deserves as much attention as the model: ratios and deltas (amount versus 30-day median, time since last transaction, distance from last location divided by elapsed time — impossible-travel speed) generalise better than raw values. Device fingerprinting, behavioural biometrics, and network signals (ASN reputation, proxy/VPN detection) feed the same scorer but decay at different rates, so each feature carries a freshness timestamp and the model learns to distrust stale inputs. Case management closes the operational loop: analyst dispositions on reviewed transactions become high-quality labels, and their queue is prioritised by expected loss, not arrival order. Regulatory duties — adverse-action reasons, data retention, model documentation — are design inputs from day one, not paperwork afterwards.

## Worked example
Hypothetical: a payments platform at 2,000 TPS peak, scoring budget 80 ms p99. Feature fetch 8 ms, GBDT inference 5 ms, policy 2 ms, leaving headroom for a graph lookup on high-value transactions only. Fraud rate 0.2%; recall 85% at 0.5% false-positive rate. On 10M transactions/day, 17,000 of 20,000 frauds are caught and 50,000 legitimate transactions challenged — which is why the grey zone routes to step-up auth rather than decline: if 90% of challenged good users pass, only 5,000 sales are lost while most fraud, lacking the second factor, fails. Thresholds are per segment because a $5 coffee and a $5,000 wire have different loss/margin ratios.

## Comparisons & trade-offs
| Approach | Strength | Weakness | Role |
|---|---|---|---|
| Rules only | explainable, instant changes | brittle, attacker-probed | hard blocks, compliance |
| GBDT tabular | fast, strong on aggregates | misses network structure | core scorer |
| Graph features/model | rings, mule networks | infra cost, latency | account/transfer fraud |
| Sequence model | behaviour-order patterns | data hungry | account takeover |
| Anomaly detection | catches novel attacks | noisy, low precision | alerting, feature input |
| Step-up auth | converts risk to friction | user drop-off | grey-zone decisions |

## Failure modes & traps
Label leakage: features computed after the outcome inflate offline scores. Training on last month's fraud while attackers shifted tactics produces confident blindness; monitor score distribution and feature drift daily. Feedback censoring: blocking everything suspicious makes precision look perfect and recall unknowable. Latency timeouts that fail open invite attack during incidents; fail to step-up or review for high-value actions. A single global threshold ignores segment economics. Reason codes are a product requirement — support and regulators need to know why a customer was declined.

## Interview follow-ups
**Q: Accuracy 99.8% — good model?** A: Meaningless at 0.2% fraud; ask recall at fixed FPR and precision at the operating threshold.
**Q: Labels take 60 days — train and monitor how?** A: Matured training windows, leading indicators (disputes, step-up failure, score drift), early-label proxies used carefully.
**Q: Attackers probe your threshold?** A: Velocity/device features, randomised step-up in a band, honeypot signals, rapid updates; never expose scores to clients.
**Q: Model service down mid-peak?** A: Cached rules, step-up for high value, allow low value with post-hoc review — segment economics decided in advance.
**Q: Why keep rules if ML is better?** A: Compliance hard blocks, instant response to a live attack, guardrails when the model drifts.

## Cheat sheet
- Score = probability; decision = expected value: block when P(fraud)·loss > margin + friction.
- Velocity windows 1m/1h/24h, device, novelty, mismatch features; streaming updates in seconds.
- PR-AUC and recall@fixed-FPR; accuracy useless under 0.1-0.5% positives.
- Delayed, censored labels: matured windows, shadow challengers.
- Grey zone → step-up auth, not decline; reason codes on every decision.

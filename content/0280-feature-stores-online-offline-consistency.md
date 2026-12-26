---
title: Feature stores: online/offline consistency
group: 14 · Data engineering for systems
order: 280
---
# Feature stores: online/offline consistency

> 14.2 Serving data & ML features · Priority P1

## Definition

A feature store is infrastructure for defining, computing, storing, and serving ML features consistently for both training (offline, bulk, historical) and inference (online, low-latency, current). Its central guarantee is point-in-time correctness: training examples use feature values as they were known at prediction time, and the same transformation logic produces values in both paths — eliminating training-serving skew, the silent killer of model quality. Examples include Feast, Tecton, Vertex AI Feature Store, and SageMaker Feature Store.

## Intuition

Models fail in production not only from bad algorithms but from features that differ between training and serving: a slightly different aggregation window, a value that leaked from the future, a stale cache. The feature store intuition is "define once, compute everywhere, join as-of": one feature definition, materialised to an offline store (warehouse/lake) for training and an online store (Redis/DynamoDB) for serving, with timestamps governing every join.

## Diagram

```
[Raw data] --> [Offline store: point-in-time joins] --> [Training]
     \------> [Online store: low-latency features] ---> [Serving]
              same transform logic both paths (no skew)
```

## How it works / Formal theory

Features are defined with entity keys (user_id, merchant_id), transformation logic, and TTL/freshness. Batch pipelines compute historical values into the offline store; streaming jobs or materialisation processes push latest values to the online store. Training set generation performs a **point-in-time join**: for each labelled event at time t, fetch the latest feature value with timestamp ≤ t (and within TTL):

```
training_row(event at t) = features where feature_ts <= t
                           and t - feature_ts <= ttl, latest such value
leakage: any feature_ts > t, or features derived from the label itself
online read: get(entity_key) -> latest materialised value, p99 < 10-20 ms
```

Skew sources are catalogued and engineered against: logic skew (different code paths — solved by shared definitions), data skew (online source fresher/older than offline), and schema skew. Streaming features (counts over last hour) need stream processors maintaining windowed aggregates and writing both stores. Feature registries version definitions; models pin feature versions so retraining reproduces inputs. Monitoring tracks feature freshness, null rates, and distribution drift (PSI/KL divergence) between training and serving populations.

## Worked example

Hypothetical: fraud model scores card transactions; features include `user_txn_count_1h`, `merchant_chargeback_rate_30d`, `amount_zscore_vs_user_history`. Training data: 50M labelled transactions over 6 months. Point-in-time join must fetch each feature as of transaction time — using today's chargeback rate would leak future fraud outcomes into training and inflate offline AUC. Online path: streaming job maintains per-user counters in Redis; scoring reads 40 features in one pipelined fetch, budget 15 ms of a 100 ms authorisation window. Hypothetical sizing: 80M active users × 40 features × ~16 B ≈ 51 GB online store before replication — a modest Redis cluster. Skew check: daily job compares online-served values logged at scoring time against offline-recomputed values for the same events; mismatch rate above 0.1% pages the platform team.

## Comparisons & trade-offs

| Approach | Consistency | Latency | Effort | Risk |
| --- | --- | --- | --- | --- |
| Feature store platform | High, PIT joins built in | Low online reads | Platform investment | Overkill for one model |
| Shared library, dual pipelines | Medium | Low | Medium | Logic drift over time |
| Warehouse-only, batch scoring | High | Hours | Low | No real-time use cases |
| Ad-hoc per-model pipelines | Low | Varies | Low initially | Skew, duplicated work |
| Streaming-only features | Medium | Lowest | High | Hard historical backfill |

## Failure modes & traps

- **Label leakage** via features computed after the event or derived from the outcome — spectacular offline metrics, useless model.
- **Training-serving skew** from reimplemented logic in the serving path; the model sees a different distribution live.
- **Stale online features**: materialisation job dies silently; model scores on week-old values. Freshness monitoring with TTL-based fallback values is essential.
- **Null handling mismatch**: offline fills 0, online returns missing; model behaviour diverges on exactly the sparse entities.
- **Entity key confusion**: features joined on account_id in training, user_id online — subtle, catastrophic.
- **Backfill inconsistency**: recomputed historical features use corrected logic while online values were produced by old logic; version and document.
- Building a feature store before having multiple models/teams that share features — platform premature optimisation.

## Interview follow-ups

**Q: Explain point-in-time correctness with an example.** A: Predicting churn on March 1 must use support-ticket counts known by March 1, not the full month; PIT join enforces feature_ts ≤ event_ts with TTL.
**Q: How do you detect training-serving skew?** A: Log served feature values with predictions, recompute offline for same events, compare distributions and exact-match rates; alert on drift.
**Q: Real-time feature (last-5-minutes velocity) design?** A: Stream processor with keyed windowed state, writes to online store and appends to offline log for PIT reconstruction; define late-data policy.
**Q: Feature freshness SLA missed — model behaviour?** A: Serve stale within TTL, else default/imputed value plus a missingness indicator the model was trained with; never block scoring on feature infra.
**Q: When skip the feature store?** A: Single batch model, features internal to one pipeline; adopt when sharing, real-time serving, or skew incidents justify it.

## Cheat sheet

- Define once; materialise offline (training) and online (serving) from shared logic.
- Point-in-time join: latest feature_ts ≤ event_ts within TTL; leakage is the enemy.
- Online store = low-latency KV (Redis/DynamoDB), p99 ~10–20 ms reads.
- Log served features; compare vs offline recompute to catch skew.
- Monitor freshness, nulls, drift (PSI); TTL + trained fallback for staleness.
- Version feature definitions; models pin versions for reproducibility.

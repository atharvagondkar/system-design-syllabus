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

## Deep dive — derivations, edge cases and decision rules

Online-offline consistency can be decomposed into two independent error terms: staleness, how old the served value is, and skew, whether the same inputs would produce the same value in both paths. Staleness is governed by the materialisation period. If features are pushed to the online store every $T$ seconds and requests arrive uniformly, the age of the value a request sees is uniform on $[0, T]$ plus pipeline lag $\ell$, so mean age is $T/2 + \ell$ and the fraction of requests seeing data older than a freshness budget $B$ is $\max(0, (T + \ell - B)/T)$. Write load moves inversely: materialising $E$ entities every $T$ seconds costs $E/T$ writes per second whether or not values changed, unless change-data-capture filters to the fraction $c$ that actually moved.

$$
\text{mean age} = \frac{T}{2} + \ell, \qquad \text{writes/s} = \frac{cE}{T}, \qquad P(\text{age} > B) = \max\left(0, \frac{T + \ell - B}{T}\right)
$$

Point-in-time correctness has a second, quieter dimension: bitemporality. A feature row has an event time, when the underlying fact was true, and a creation or ingestion time, when the system could first know it. Joining only on event time lets backfilled or corrected values leak into training rows dated before the correction existed, even though event-time order looks clean. Strict point-in-time joins constrain both clocks.

**Second example (hypothetical).** A subscription churn model serves 12 million accounts with 25 features each. Materialising hourly ($T = 3{,}600$ s, lag $\ell = 300$ s) gives mean feature age of 35 minutes and, against a 45-minute freshness budget, about $(3{,}900 - 2{,}700)/3{,}600 = 33\%$ of requests exceed budget. Full materialisation writes $12 \times 10^6 / 3{,}600 \approx 3{,}333$ entity updates per second; with change filtering at $c = 4\%$ that falls to about 133 per second. Sensitivity check: halving $T$ to 30 minutes cuts mean age to 20 minutes and budget violations to zero, but doubles write load; doubling entities to 24 million doubles writes and online storage while leaving age unchanged, because age depends on period, not population. If lag $\ell$ doubles to 600 s instead, mean age rises only to 40 minutes yet violations jump, showing tail freshness is lag-sensitive while average freshness is period-sensitive — monitor both separately.

Edge cases beyond leakage and stale jobs: entity merges and splits, where two account IDs become one and historical features must be re-keyed or training rows point at a dead entity; TTL boundary semantics, where a feature exactly at TTL age is included offline but expired online, producing skew concentrated on sparse entities; on-demand transformations whose code version differs between the training library and the serving runtime, so identical inputs diverge; cold entities whose default values dominate early predictions, meaning the model's behaviour on defaults, not on real features, decides new-user quality; daily features computed in a timezone that shifts with daylight saving, so the offline window and online window disagree twice a year; and deleted entities whose features persist online after erasure, turning a consistency system into a compliance liability.

Decision rules: if freshness violations matter more than mean age, then attack pipeline lag $\ell$ before shortening $T$, because the tail term is lag-driven. If only a small fraction $c$ of entities change per period, then use change-data-capture materialisation rather than full pushes, because write cost scales with $cE/T$, not $E/T$. If corrections and backfills are common in source data, then require bitemporal point-in-time joins with creation-time cutoffs, because event-time-only joins leak future knowledge. If a feature's offline and online code cannot literally be the same artifact, then log served values and replay-compare continuously, because skew will otherwise be discovered by model metrics weeks later. If one model and one team own all features, then skip the platform and share a library, because the store's value is coordination across consumers, not storage.

### Sources

- [Feast documentation — point-in-time joins and online serving](https://docs.feast.dev/)
- [Amazon SageMaker Feature Store developer guide](https://docs.aws.amazon.com/sagemaker/latest/dg/feature-store.html)

## Cheat sheet

- Define once; materialise offline (training) and online (serving) from shared logic.
- Point-in-time join: latest feature_ts ≤ event_ts within TTL; leakage is the enemy.
- Online store = low-latency KV (Redis/DynamoDB), p99 ~10–20 ms reads.
- Log served features; compare vs offline recompute to catch skew.
- Monitor freshness, nulls, drift (PSI); TTL + trained fallback for staleness.
- Version feature definitions; models pin versions for reproducibility.

---
title: Recommendation system design
group: 15 · AI/ML system design
order: 306
---
# Recommendation system design

## Definition
A recommendation system ranks items for a user under latency and freshness constraints, typically in stages: candidate generation retrieves hundreds from millions, a ranking model scores them with rich features, and a re-ranking layer applies business rules, diversity, and safety filters. Offline pipelines train models and build embeddings; online services fetch features, score, and log impressions for the next training round. The objective is a proxy — clicks, watch time, purchases, retention — and choosing that proxy is a product decision with measurable side effects.

## Intuition
No single model can score a catalogue of 100M items in 100 ms, so the funnel trades recall for speed at each stage. Candidate generation is a librarian pulling plausible shelves; ranking is the careful reader; re-ranking is the editor who refuses ten near-identical items in a row. Popularity is a strong prior but a trap: showing only what already gets clicks starves new items and narrows taste.

## Diagram

```
[User/item signals] --> [Candidate generation: ~1000] --> [Ranker]
                                                              |
                                                              v
                                              [Re-ranker: diversity/rules]
```

## How it works / Formal theory
Candidate sources run in parallel and merge: two-tower embedding retrieval (user and item towers trained so dot product predicts interaction, served via ANN indexes such as HNSW), collaborative filtering (matrix factorisation), content-based similarity, trending lists, and social-graph signals. Each source returns 100-1,000 candidates tagged by source for debugging.

The ranker is usually gradient-boosted trees or a deep network (wide-and-deep, DCN, transformer over interaction history) predicting several heads: P(click), P(like), P(share), expected watch time. A value model combines them:

```
score = w1·P(click) + w2·P(like) + w3·E[watch_minutes] - w4·P(hide/report)
two-tower: score(u,i) = <f(u), g(i)> / (||f(u)||·||g(i)||)
loss: softmax over in-batch negatives, or BCE with sampled negatives
```

Features split into user (history), item (category, age, quality), context (device, time, surface), and crosses (user-category affinity). Online feature stores serve precomputed aggregates; streaming pipelines update session features in seconds. Position bias corrupts labels — items shown first get clicked more — so log position and use inverse-propensity weighting or position as a training-only feature. Exploration (epsilon-greedy or Thompson sampling on a small slice) gathers data on uncertain items; without it, feedback loops fossilise. Latency budget example: retrieval 20 ms, feature fetch 15 ms, ranking 30 ms, re-rank 5 ms, targeting p99 under 200 ms. Per-user candidate lists may be cached for minutes, invalidated on strong signals.

Freshness has two clocks: item freshness (new uploads must become recommendable in minutes, requiring streaming ingestion into candidate indexes) and user-state freshness (a session's last three clicks should already influence the next slate). Systems therefore pair a slow, stable long-term profile with a fast session model, blending scores by confidence. Diversity is enforced mechanically, not hoped for: maximal marginal relevance penalises candidates similar to already-selected items, and per-creator or per-category caps prevent one source flooding the slate. Measurement separates short-term engagement from long-term retention using holdout groups kept on a stable policy for weeks, because a ranker can win every session metric while slowly training users to visit less often.

## Worked example
Hypothetical: a video app with 50M items, 20M daily users, 100M home-feed requests/day (≈1,160 QPS average, 4,000 peak). Six candidate sources return 300 each; dedupe leaves ~900; the ranker scores 900 at 0.02 ms/item batched, about 18 ms. Offline, a two-tower model trains on 2B interactions; item embeddings (50M × 128 dims × 2 bytes fp16 ≈ 12.8 GB) rebuild hourly and push to ANN shards. Success is watch time per session with guardrails on hide-rate and creator diversity; a model lifting clicks 2% but hides 10% is rejected by value-model weights, not by taste.

## Comparisons & trade-offs
| Approach | Strength | Weakness | Fits |
|---|---|---|---|
| Popularity/trending | robust cold start | no personalisation | new users, news |
| Matrix factorisation | simple, strong CF signal | cold items invisible | stable catalogues |
| Two-tower ANN | scales to 100M items | weak feature interaction | candidate generation |
| GBDT ranker | tabular features, fast | limited sequence modelling | mid-scale ranking |
| Transformer ranker | history sequences, multi-task | GPU cost, latency | large feeds |
| Rules re-ranking | controllable diversity/safety | hand-tuned, brittle | final ordering |

## Failure modes & traps
Feedback loops: the model trains on its own choices, amplifying early winners; mitigate with exploration traffic and unbiased logging. Training-serving skew: offline features computed differently from online ones silently degrade quality; share one feature definition. Label leakage, e.g. aggregates including the current impression. Cold start needs content features and popularity fallbacks, not empty lists. Optimising clicks alone produces clickbait; multi-objective value models with negative-signal penalties are the corrective. A ranker with no per-source candidate logging cannot be debugged when quality drops.

## Interview follow-ups
**Q: Brand-new user?** A: Popularity plus context (locale, time, onboarding picks), then fast session-based adaptation within first interactions.
**Q: Why not one big model over the whole catalogue?** A: Scoring 50M items per request is computationally absurd; the funnel spends expensive computation only on plausible candidates.
**Q: Clicks rose, retention fell?** A: Proxy misalignment or clickbait; inspect negative signals, diversify objectives, judge by retention cohorts.
**Q: Offline evaluation?** A: Time-split holdout, NDCG/recall@k for retrieval, AUC and calibration for ranking — then confirm with an online A/B test.
**Q: Exploration budget?** A: A small percentage of slots targeted at new or uncertain items, with propensity logging for unbiased training.

## Cheat sheet
- Funnel: sources → ~1,000 candidates → ranker → re-ranker with diversity/safety rules.
- Two-tower dot product + ANN retrieval; multi-head ranker; value model with penalties.
- Log impressions with position and propensity; correct position bias in training.
- Shared feature definitions offline/online; streaming session features.
- Guardrails: hide/report rate, diversity, cold-start coverage — not clicks alone.

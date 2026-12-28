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

## Deep dive — derivations, edge cases and decision rules

### Candidate recall caps everything downstream
A ranker cannot promote an item retrieval never returned. If candidate generation recall at $K$ is $R_K$, and the ranker places a relevant retrieved item in the visible slate with probability $q$, end-to-end success is bounded by:

$$P(\text{shown relevant}) \le R_K \cdot q$$

Improving the ranker while $R_K$ stays at $0.55$ has a hard ceiling. ANN search trades recall for latency through graph exploration width, often called $ef$ in HNSW: larger $ef$ visits more nodes, raising recall and CPU roughly together. Candidate-source merging has a similar budget identity. If six sources each return $300$ items with pairwise overlap, unique candidates may be only $900$, meaning half the retrieval work duplicates other sources. Source value should be measured by marginal contribution: unique relevant items that no other source found, divided by latency and infrastructure cost. Training with in-batch negatives introduces popularity bias because frequent items appear as negatives more often; log-Q correction subtracts log sampling probability from logits to counter that distortion.

### Podcast discovery, varying exploration share
Consider a hypothetical podcast app with $8$ million daily users and $2$ million episodes, different from a video feed because episodes are long and completion is a strong signal. Candidate generation returns $600$ unique episodes; offline recall@600 for episodes users eventually finish is $0.62$. A ranker improvement raising $q$ from $0.70$ to $0.75$ lifts the bound from $0.434$ to $0.465$. By contrast, adding a transcript-similarity source that raises recall@600 to $0.70$ lifts it to $0.525$ at the original $q$, suggesting retrieval investment dominates. Exploration sensitivity: reserving $1$ of $20$ slate positions for uncertain new podcasts costs little if those slots displace rank-$20$ items with $2\%$ completion probability, expected loss about $0.02$ completions per slate before learning value. If exploration instead displaces top-three positions with $18\%$ completion probability, immediate cost rises ninefold. Placement of exploration is therefore as important as its percentage. With $8$ million slates daily, even $1\%$ exploration on one low slot yields $80{,}000$ labelled trials per day.

### Feedback pathologies specific to ranking
Completion labels favour short episodes unless normalised by duration, teaching the system to prefer brevity over satisfaction. Autoplay creates false positives: an episode left playing while the user sleeps looks like engagement. Creator gaming appears once ranking features are inferred, with keyword-stuffed titles and misleading thumbnails. Position bias interacts with diversity rules, because items demoted for similarity receive fewer impressions and then look intrinsically unpopular. Embedding drift after a two-tower retrain can make cached user vectors incompatible with new item vectors if versions are mixed. Cold-start users with one accidental click get over-personalised slates before the system has evidence. Finally, optimising next-episode completion can cannibalise subscriptions, which may matter more over ninety days.

### Rules for funnel and exploration budgets
If recall@K for eventually consumed items is below $0.6$, then fund candidate generation before ranker complexity. If a source contributes under $2\%$ unique relevant candidates while consuming over $15\%$ of retrieval latency, then shrink or retire it. If ANN recall falls more than $2$ points when $ef$ is halved, then keep the higher setting for head traffic and use cheaper search only for low-value surfaces. If exploration slots sit below rank $10$, then a $5\%$ slot share is usually affordable; if they enter the top three, then cap exploration near $1\%$ unless uncertainty is exceptional. If a model lifts clicks but hide or unsubscribe rate rises beyond its guardrail, then reject it regardless of engagement gain. If item embeddings change version, then invalidate user-vector caches atomically with the index swap.

Offline replay must respect time order. Training on interactions that occurred after the candidate slate was generated leaks future popularity into supposedly historical decisions. A strict timestamp cutoff for features, embeddings, and labels keeps replay honest, even though it usually makes offline gains look smaller than a leaky evaluation promised.

### Sources
- [TensorFlow Recommenders](https://www.tensorflow.org/recommenders)
- [Wide and Deep Learning paper](https://arxiv.org/abs/1606.07792)

## Cheat sheet
- Funnel: sources → ~1,000 candidates → ranker → re-ranker with diversity/safety rules.
- Two-tower dot product + ANN retrieval; multi-head ranker; value model with penalties.
- Log impressions with position and propensity; correct position bias in training.
- Shared feature definitions offline/online; streaming session features.
- Guardrails: hide/report rate, diversity, cold-start coverage — not clicks alone.

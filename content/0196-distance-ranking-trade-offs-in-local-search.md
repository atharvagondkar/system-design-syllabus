---
title: Distance/ranking trade-offs in local search
group: 9 · Real-time & geo
order: 196
---
# Distance/ranking trade-offs in local search

## Definition

Distance/ranking trade-offs in local search concern how a system orders nearby results — restaurants, drivers, stores, listings — when the closest option is rarely the best option. Ranking blends distance or travel time with relevance, quality, price, availability, and personalisation, while retrieval must first find candidates efficiently from a spatial index. The core tension is that pure distance sorting is cheap and explainable but often wrong for users, whereas rich scoring over too many candidates is expensive and can bury genuinely nearby options under promoted or merely popular distant ones.

## Intuition

Nobody wants the nearest coffee shop if it is closed, terrible, or across a river with no bridge; nobody wants the best coffee shop in the city if it is forty minutes away. Local ranking is a negotiation between geography and merit, and the exchange rate depends on intent: 'coffee near me' walking means distance dominates, 'best biryani in the city' for delivery means quality can outbid several extra kilometres. Systems encode that exchange rate explicitly instead of pretending distance alone is neutral.

## Diagram

```
[Candidates in radius] --> [Score: distance, ETA, rating, price]
                                  |
                                  v
                    [Ranked results]  (trade distance vs quality)
```

## How it works / Formal theory

Retrieval comes first: a spatial index (geohash/S2/H3 cells, R-tree, or a search engine's geo fields) returns candidates within a radius or the k nearest, expanding the radius until enough candidates exist — sparse areas search wider, dense areas narrower. Straight-line distance is a filter, not the truth: road-network travel time, barriers, and one-way systems can make the geographically nearest option the slowest to reach, so top candidates may be re-scored with routing or ETA calls, budgeted because matrix computations cost money and latency.

```
score = w_q·quality + w_r·relevance − w_d·distance_decay(d) − w_p·price_penalty
distance_decay often exp(−d/λ) or 1/(1+d); λ encodes intent (walk vs drive vs delivery)
candidate generation: radius expand until N candidates or max radius hit
```

Scoring combines normalised signals: rating with Bayesian shrinkage so a 5.0 from three reviews does not beat 4.7 from three thousand, review count, open-now status, price band, fulfilment time, and personalisation. Learning-to-rank models train on clicks and orders, but position bias contaminates labels — results shown first get clicked because they were first — so training needs bias correction or interleaving experiments.

Guardrails keep ranking honest and useful: hard filters for closed/unavailable, diversity so ten near-identical listings do not fill page one, sponsored slots labelled and capped, and distance displayed truthfully even when ranking demotes the nearest. Freshness matters: a restaurant that just closed or a driver who just went offline must leave the candidate set within seconds, tying ranking to the same TTL discipline as location ingestion.

## Worked example

Hypothetical: a food-delivery search at 19:30 returns 400 restaurants within 5 km. Scoring all 400 with live ETA matrix calls is wasteful; the system pre-scores with straight-line distance and quality, takes the top 40, then fetches road ETAs for those. Restaurant A is 800 m away, rated 3.9, ETA 35 minutes because its kitchen is slammed; B is 2.5 km away, rated 4.6, ETA 25 minutes. With delivery-intent weights, B ranks first and A appears lower with its honest ETA shown. In walking mode with a small λ, A would win. Same candidates, different exchange rate between distance and merit — that parameter choice is the product decision.

## Comparisons & trade-offs

| Option | Strengths | Costs / when it loses |
|---|---|---|
| Pure distance sort | Explainable, cheap, matches 'nearest' intent literally | Ignores quality, openness, barriers; nearest can be worst |
| Weighted score blend | Tunable intent via λ and signal weights; transparent | Weight tuning is fiddly; signals must be normalised carefully |
| Learning-to-rank model | Captures interactions humans miss; optimises real outcomes | Position bias, cold start, explainability and debugging cost |
| ETA-based ranking | Ranks by what users feel: time, not kilometres | Routing calls cost latency/money; ETA errors become ranking errors |

## Failure modes & traps

- Ranking by straight-line distance across a river, highway, or gated area where the nearest pin is a long detour away.
- Letting tiny-sample 5.0 ratings outrank proven 4.7s by skipping Bayesian shrinkage or a minimum-review threshold.
- Training learning-to-rank on raw clicks without position-bias correction, teaching the model that whatever ranked first deserves to rank first.
- Fixed search radius in sparse areas returning zero results instead of expanding until a minimum candidate count is met.
- Stale availability: closed restaurants or offline drivers ranking highly because open-now and status signals lag reality.
- Sponsored results silently outranking better nearby options until users learn the list cannot be trusted and stop scrolling.

## Interview follow-ups

**Q1. How do you generate candidates efficiently?** Spatial index lookup over covering cells with radius expansion until enough candidates exist, then exact distance filtering and scoring on that bounded set.

**Q2. Distance or ETA for ranking?** Distance for filtering and walking intent; ETA re-scoring for top candidates when fulfilment time is what users experience, budgeted to a shortlist.

**Q3. How do you stop rating noise dominating?** Bayesian shrinkage toward the mean by review count, plus recency weighting so old glory does not mask recent decline.

**Q4. How do you evaluate ranking changes?** Offline relevance judgements plus online A/B tests on orders/conversion and time-to-decision, watching distance distribution of chosen results for sanity.

## Cheat sheet

- Retrieve with spatial index + expanding radius; score a bounded candidate set.
- score = quality/relevance terms − distance decay; λ encodes walk vs drive vs delivery intent.
- Straight-line distance filters; road ETA re-scores the shortlist.
- Bayesian-shrink ratings by review count; hard-filter closed/unavailable.
- Correct position bias before learning-to-rank on clicks.

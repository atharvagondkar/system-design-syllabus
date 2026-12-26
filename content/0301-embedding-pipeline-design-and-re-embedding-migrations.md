---
title: Embedding pipeline design and re-embedding migrations
group: 15 · AI/ML system design
order: 301
---
# Embedding pipeline design and re-embedding migrations

> 15.2 RAG, agents & ML platforms · Priority P1

## Definition

An embedding pipeline converts documents and queries into vectors with a chosen embedding model, keeping indexes fresh as content changes, and migrates the corpus when the model changes. Re-embedding migration is the hard part: vectors from different models (or versions/dimensions) live in incomparable spaces, so the entire corpus must be re-embedded and re-indexed without downtime, mixed-space queries, or losing updates that arrive mid-migration.

## Intuition

Embeddings are a derived view of your corpus, like a search index: rebuildable in principle, expensive at scale, and invalidated wholesale by model upgrades. Treat embedding model version as part of the data schema. The pipeline's job is continuous freshness for new content plus safe, verifiable, reversible wholesale rebuilds when the model improves.

## Diagram

```
[Corpus] --> [Embedding model vN] --> [Index vN]  (version = schema)
   migrate: dual-write / backfill to vN+1, cut over, never mix vectors
```

## How it works / Formal theory

Pipeline shape: source changes (CDC/webhooks/batch diff) → chunking (versioned) → embedding workers (GPU batch inference or API calls, rate-limited, retrying) → index writer with metadata (doc version, chunk hash, embedding model version). Content hashing skips unchanged chunks: re-embedding only deltas cuts cost enormously on edit-heavy corpora. Batch embedding throughput maths:

```
migration time = total_chunks / (workers x chunks_per_sec_per_worker)
100M chunks, API at 5k chunks/s aggregate -> 20,000 s ~= 5.6 h (rate-limit bound)
self-hosted: embedding model small; 1 GPU ~ 2-10k short chunks/s batched
cost = chunks x tokens_per_chunk x price_per_token (API) or GPU-hours
dual-index: build v2 index alongside v1; dual-write updates to both;
  shadow-query v2; cutover reads; keep v1 for rollback window
```

Migration pattern is expand-contract: new index built from snapshot, change stream replayed into both indexes (dual-write or log tailing), validation (recall@k on labelled queries, probe documents), traffic cutover by config, old index retired after rollback window. Query-side embedding must switch atomically with index cutover — query vectors from model v1 against v2 index return garbage silently, the classic migration bug. Chunking changes force the same migration as model changes; bundle them deliberately rather than migrating twice.

## Worked example

Hypothetical: 40M chunks, embedding upgrade promises +4 points recall@10 and half the dimensions (1024→512, halving index memory). API embedding at hypothetical $0.02 per 1M tokens, mean chunk 400 tokens: 16B tokens → $320k list-price shock; self-hosted batch on rented GPUs: at 5k chunks/s/GPU, 40M chunks = 8,000 GPU-seconds ≈ 2.2 GPU-hours of pure inference — realistically a day with pipeline overhead, at trivial compute cost. The lesson: embedding compute is cheap; pipeline engineering, rate limits, and validation dominate. Plan: snapshot corpus, build v2 index over 2 days with dual-write of live updates (hypothetical 200k chunk changes/day replayed to both), shadow evaluation on 2k labelled queries confirms recall gain, cutover reads with query-embedding switch in same config flip, v1 retained 2 weeks. Rollback is a config flip, not a rebuild.

## Comparisons & trade-offs

| Approach | Freshness | Cost | Complexity | Fits |
| --- | --- | --- | --- | --- |
| Batch re-embed (scheduled) | Hours–days | Low, predictable | Low | Slow-changing corpora |
| Streaming incremental | Seconds–minutes | Always-on workers | Medium | Freshness-sensitive RAG |
| Hash-skip deltas | Same as trigger | Saves most compute | Medium | Edit-heavy corpora |
| Dual-index migration | No downtime | 2x index storage briefly | High | Model upgrades |
| In-place re-embed | Risky window | Low | Low | Never at scale |

## Failure modes & traps

- **Mixed vector spaces**: query embedded with new model, index still old (or partial) — silent recall collapse; version-pin query+index together, assert in code.
- **Lost updates during migration**: snapshot built, live edits applied only to old index; dual-write/change replay with reconciliation counts.
- **Chunk-hash collisions with metadata changes**: content unchanged but ACLs changed; hash must cover permission-relevant metadata or handle separately.
- **Rate-limit/API cost blowup** on full-corpus re-embedding via paid APIs without maths first.
- **Validation by vibes**: cutover without labelled recall comparison and probe queries.
- **Deletion resurrection**: documents deleted during migration reappear in new index from stale snapshot; tombstone replay ordered correctly.
- Embedding worker backlog silently ageing freshness SLA; queue depth and lag alerts.

## Interview follow-ups

**Q: Zero-downtime embedding migration steps?** A: Dual-index build, dual-write/replay changes, shadow eval, atomic cutover of index+query model, rollback window, retire old.
**Q: How do you avoid re-embedding unchanged content?** A: Content hash per chunk stored with vector; pipeline embeds only new/changed hashes.
**Q: Streaming vs batch embedding?** A: Freshness SLA decides; streaming for minutes-level, batch for daily corpora; hybrid with batch backfill.
**Q: Dimension reduction trade-off?** A: Halving dims halves index memory and speeds search; validate recall impact — modern models tolerate truncation (Matryoshka) well.
**Q: Cost estimate for re-embedding 100M chunks?** A: Tokens total × API price vs GPU-hours at measured chunks/s; usually self-hosted batch wins by orders of magnitude.

## Operational notes

Pipeline observability should track embedding lag per source, chunks embedded per minute, hash-skip rate, index write errors, and freshness of the oldest unprocessed change. Those signals distinguish a healthy quiet corpus from a silently stalled connector. Cost reporting per source also matters: one noisy source re-embedding its entire corpus hourly can dominate spend, and hash-skip effectiveness is the metric that exposes it.

## Cheat sheet

- Embedding model version is schema; vectors from different models never mix.
- Hash-skip unchanged chunks; dual-write during migrations; replay deletions.
- Cut over index and query embedding atomically; keep rollback index.
- Validate recall@k on labelled queries before cutover.
- Embedding compute is cheap self-hosted; API rate limits/cost dominate otherwise.
- Bundle chunking changes with model migrations to migrate once.

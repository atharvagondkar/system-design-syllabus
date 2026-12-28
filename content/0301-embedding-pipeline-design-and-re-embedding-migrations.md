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

## Deep dive — derivations, edge cases and decision rules

### Why catch-up, not inference, sets migration duration
Let $N$ be snapshot chunks, $R$ sustained embedding-plus-indexing throughput, and $\lambda$ live chunk changes per second arriving during the build. If changes are replayed only after the snapshot finishes, backlog grows as $\lambda N/R$, and replay itself creates more backlog. Total time is therefore a geometric series rather than a simple quotient:

$$T=\frac{N}{R}+\frac{\lambda N}{R^2}+\frac{\lambda^2 N}{R^3}+\cdots=\frac{N}{R-\lambda},\qquad \lambda<R$$

The denominator is the lesson. At $\lambda/R=0.1$, migration takes $11\%$ longer than the naive estimate; at $0.5$ it doubles; at $0.9$ it takes ten times longer, and at $\lambda\ge R$ it never converges. Dual-writing live changes from the start removes the series, but only if dual-write capacity is provisioned separately and ordering by document version prevents an older replay overwriting a newer edit. Index memory follows $M=N d b(1+o)$, where $d$ is dimension, $b$ bytes per component, and $o$ graph overhead. For HNSW, neighbour lists often add $32$--$128$ bytes per vector before metadata, so halving $d$ rarely halves resident memory.

### A legal archive, with sensitivity to churn
Consider a hypothetical legal archive of $12$ million chunks migrating from $768$ to $384$ dimensions, distinct from a general support corpus because deletions carry compliance deadlines. Measured end-to-end throughput is $R=4{,}000$ chunks/s, including tokenisation, GPU inference, HNSW insertion, and object-store reads. Snapshot time alone is $12{,}000{,}000/4{,}000=3{,}000$ s, or $50$ minutes. Live churn is $\lambda=300$ chunks/s, so replay-after-snapshot gives $T=12{,}000{,}000/3{,}700\approx54$ minutes, a modest penalty. Sensitivity is nonlinear: if a litigation hold release raises churn to $2{,}000$ chunks/s, $T$ becomes $100$ minutes; at $3{,}600$ chunks/s it becomes $8.3$ hours. Memory at fp16 falls from $12\mathrm{M}\times768\times2=18.4$ GB of raw vectors to $9.2$ GB, but with $96$ bytes/vector of graph and metadata overhead, totals move only from $19.6$ GB to $10.4$ GB. If recall@20 drops from $0.91$ to $0.895$ under truncation, the saving buys roughly one fewer index node, not a new architecture.

### Where migrations quietly corrupt results
Tombstones are the sharpest edge: a document deleted after snapshot but before cutover must not reappear, so deletion events need sequence numbers and must be applied after any older snapshot record. Permission changes behave similarly; re-embedding text while copying stale ACL metadata can widen access even though vectors are correct. Chunk-boundary changes invalidate hash-skip logic because identical source text yields different chunk hashes, causing an unexpected full rebuild. Partial shard cutover is another failure: if some shards serve model $v_{2}$ while query embedding still emits $v_{1}$, recall collapses on only part of traffic and aggregate dashboards may look merely noisy. Finally, quantised indexes built during migration need their own validation, since product-quantiser codebooks trained on a biased early slice can distort rare legal terminology.

### Thresholds for choosing the migration shape
If $\lambda/R<0.2$ and the corpus rebuilds within one maintenance window, then snapshot plus ordered replay is acceptable. If $\lambda/R\ge0.2$, then dual-write from the first minute and reserve at least $2\lambda$ replay capacity. If deletion or ACL propagation has a deadline under one hour, then tombstones and metadata must stream independently of vector backfill, with reconciliation counts per tenant. If projected memory saving is under $25\%$ after graph overhead, then do not accept any recall loss above $0.5$ percentage points for dimension reduction alone. If shadow recall@k on labelled queries is not at least equal within its confidence interval, then keep the old index authoritative regardless of build completion. Cut over only when shard-level version assertions pass for $100\%$ of replicas.

Reconciliation deserves its own budget line: comparing chunk counts, tenant totals, and sampled hashes between indexes catches silent drops that recall sampling may miss. A mismatch rate above $0.01\%$ should pause cutover, because at twelve million chunks that already represents roughly $1{,}200$ missing or duplicated passages requiring investigation before users encounter gaps.

### Sources
- [OpenAI embeddings guide](https://platform.openai.com/docs/guides/embeddings)
- [pgvector project](https://github.com/pgvector/pgvector)

## Cheat sheet

- Embedding model version is schema; vectors from different models never mix.
- Hash-skip unchanged chunks; dual-write during migrations; replay deletions.
- Cut over index and query embedding atomically; keep rollback index.
- Validate recall@k on labelled queries before cutover.
- Embedding compute is cheap self-hosted; API rate limits/cost dominate otherwise.
- Bundle chunking changes with model migrations to migrate once.

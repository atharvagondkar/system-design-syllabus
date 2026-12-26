---
title: Deployment strategies for stateful and AI workloads
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 449
---
# Deployment strategies for stateful and AI workloads

> 18.4 IaC, CI/CD & release engineering · Priority P1

## Definition

Deployment strategies for stateful and AI workloads adapt release mechanics to systems where state, data gravity or model behaviour make simple rolling updates unsafe: databases, queues, search indexes, vector stores, and model serving with large weights, warmup costs and quality (not just error-rate) regression risk.

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           | Deployment strategies for stateful and |
           |              AI workloads              |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

Stateless services roll; stateful systems migrate. The release unit includes data format, replication topology and — for AI — model weights, prompts, embedding versions and eval results. Rollback may mean restoring data or re-embedding a corpus, not just redeploying a container.

## How it works

Stateful patterns:
- **Expand-contract migrations**: add new schema/columns, dual-write or backfill, switch reads, contract old schema — each step independently deployable and reversible.
- **Blue/green with replication**: new cluster replicates from old (logical replication/CDC), cutover with brief write pause or proxy switch, old cluster retained for rollback window.
- **Rolling with quorum awareness**: stateful sets upgrade one replica at a time respecting quorum (etcd, Kafka, Cassandra), PodDisruptionBudgets, and data rebalancing time in the rollout budget.
- **Shadow writes/reads**: new system receives mirrored traffic, results compared, no user impact until confidence is earned.

AI workload specifics:
- **Model versioning as release artifact**: weights + tokenizer + prompt templates + retrieval index version pinned together; canary by traffic percentage with quality metrics (eval scores on live sampled traffic, refusal rate, latency, cost per request), not only 5xx.
- **Embedding/index upgrades**: dual-index, shadow-query comparison, alias cutover; never mix vector spaces.
- **Warmup**: GPU model loading, CUDA graph capture, prefix-cache warming and autoscaling headroom before shifting traffic; cold replicas fail latency SLOs even when "healthy".
- **Fallback tiers**: smaller model or cached responses when primary saturates; quality degradation is a designed state with user-visible honesty where required.

```
cutover_risk ≈ data_divergence_window × write_rate   (minimise window, verify with checksums/counts)
canary_quality_gate: promote if eval_score ≥ baseline − δ AND p95_latency ≤ SLO AND cost_per_request ≤ budget
```

Backup/restore is part of deployment: snapshot before migration, tested restore path, and a decision point after which rollback becomes roll-forward (once new-format writes exist that old code cannot read).

Release planning for these workloads includes data validation gates: row counts, checksums, referential integrity and sampled record comparison between old and new systems before cutover, plus continuous divergence monitoring during dual-run periods. For AI systems, evaluation sets must cover the slices that matter commercially and for safety — languages, customer tiers, adversarial prompts — with thresholds agreed before the canary starts, not negotiated after ambiguous results. Communication is part of the strategy: support teams briefed on behaviour changes, status-page language prepared, and a named decision-maker for abort calls during the window.

## Worked example

Hypothetical: upgrading a RAG platform's embedding model and vector index for 40M chunks. Plan: build new index in parallel (dual-index storage cost for 2 weeks), shadow-evaluate on 2,000 golden queries (recall@50 must improve ≥3 points, citation precision not regress), canary 5% of traffic with live quality sampling, alias cutover, old index retained 14 days for rollback. Simultaneously the generation model canary runs separately — never change embedding and generation in one release, or regression attribution becomes impossible. Stateful analogue: Postgres major upgrade via logical replication to new cluster, cutover in a 2-minute write pause, old cluster kept 7 days.

## Comparisons & trade-offs

| Strategy | Best for | Cost | Rollback |
|---|---|---|---|
| Rolling (quorum-aware) | Replicated stateful sets | Low | Slow, version-skew limits |
| Blue/green + replication | DB upgrades, index rebuilds | 2× capacity during window | Fast until write divergence |
| Expand-contract | Schema evolution | Engineering time | Per-step reversible |
| Shadow traffic | New models/engines | Duplicate compute | Instant (no user impact) |
| Canary with quality gates | Model/prompt changes | Eval infrastructure | Traffic shift back |

## Failure modes & traps

Schema migration and app deploy in one irreversible step; rollback plan that ignores writes made on the new version; canary judged on error rate while answer quality silently drops; GPU replicas receiving traffic before warmup; index alias cutover without dual-index evaluation; stateful rolling update violating quorum during AZ failure; feature flags hiding model changes from eval coverage.

## Interview follow-ups

**Q: Database major-version upgrade with near-zero downtime?** A: Logical replication to new cluster, catch-up monitoring, proxy cutover, validation queries, retained old cluster; rehearse on a restored snapshot.

**Q: Prompt change deployment?** A: Version prompts like code, offline eval gate, canary with live quality sampling, instant rollback by config — treat as model change.

**Q: Kafka/broker upgrades?** A: Rolling broker restarts respecting ISR/quorum, protocol version pinning, client compatibility matrix, rebalancing throttled.

**Q: When is roll-forward the only option?** A: After irreversible data transformation; state the point of no return in the release plan before starting.

**Q: Cost of dual-running?** A: Budget duplicate capacity for the evaluation window; it is insurance priced against outage/regression cost.

## Cheat sheet

- Expand-contract schemas; blue/green with replication for big stateful moves.
- Model + prompt + index versions release together; canary on quality, not just errors.
- Dual-index for embedding changes; shadow before serving.
- Warm GPU replicas before traffic; design fallback tiers.
- Name the point of no return; snapshot and test restore before crossing it.

## Primary sources


- AWS Documentation, What Is AWS Control Tower? (landing zone, controls, Account Factory): https://docs.aws.amazon.com/controltower/latest/userguide/what-is-control-tower.html
- Google Cloud Documentation, Landing zone design in Google Cloud: https://cloud.google.com/architecture/landing-zones
- Microsoft Learn, Comparing AKS with other Azure container options (AKS Automatic, Container Apps, Functions): https://learn.microsoft.com/en-us/azure/aks/compare-container-options-with-aks

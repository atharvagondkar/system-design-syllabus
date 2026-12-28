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

## Deep dive — derivations, edge cases and decision rules

### Catch-up time and warmup capacity set the cutover window

Replication-based cutovers (logical replication, CDC, dual-index builds) succeed only if the replica applies changes faster than the primary generates them. With backlog $B$ bytes or rows, apply rate $a$, and incoming write rate $w$,

$$T_{catchup} = \frac{B}{a-w}, \qquad \text{required headroom} = \frac{a}{w} > 1$$

and as $a$ approaches $w$, catch-up time explodes hyperbolically — a replica applying at $1.05\times$ the write rate needs twenty times longer to clear a backlog than one at $2\times$. AI serving has the analogous warmup term: a GPU replica must load weights, capture graphs, and fill prefix caches before it meets latency SLOs, so effective capacity during a rollout is $C_{ready}$, not $C_{started}$; shifting traffic by replica count instead of ready capacity overloads the warm subset. Batching deepens the trade: larger inference batches raise throughput per GPU but add queueing delay per request, so the canary that improves cost per request can simultaneously breach p95 latency.

### Second example: fraud-scoring model and feature store upgrade

Imagine a hypothetical payments fraud platform scoring $3{,}500$ transactions/second, upgrading both its gradient-boosted model and the feature-store schema feeding it. The new feature store backfills $2.8$ billion rows while live updates arrive at $40{,}000$ rows/second; the replica applies $95{,}000$ rows/second, so clearing a $600$-million-row initial snapshot gap takes $600\text{M}/(95\text{k}-40\text{k}) \approx 10{,}900$ seconds, about $3$ hours, after which lag stays near zero. Sensitivity: if peak write rate rises to $80{,}000$ rows/second during a sale, surplus falls to $15{,}000$/second and catch-up stretches to $11$ hours, missing the maintenance window — the fix is throttling backfill priority, adding apply parallelism, or scheduling cutover away from peak. Model canary runs separately at $2\%$ of traffic ($70$ scores/second): with a baseline fraud-catch rate measured on labelled outcomes arriving $48$ hours later, live quality signals are limited to score-distribution drift and latency for the first two days, so promotion criteria must pre-commit to drift thresholds (for example population stability index under $0.1$) rather than pretending outcome quality is observable in real time. GPU/CPU warmup for the new model takes $90$ seconds per replica; with $24$ replicas rolling four at a time, ready capacity dips by about $17\%$ for roughly $9$ minutes, which the autoscaler must pre-provision.

### Edge cases unique to stateful and AI releases

Dual-write periods diverge when one side rejects writes the other accepts, and reconciliation jobs become permanent. Embedding or feature-schema changes silently shift model inputs, degrading quality with no error-rate signal. Rollback after new-format writes exist is a data migration, not a deploy. Stateful rolling upgrades during an AZ failure can breach quorum if PodDisruptionBudgets ignore concurrent voluntary and involuntary disruptions. Shadow traffic that writes to shared downstream systems double-charges customers or pollutes training data with synthetic outcomes.

### Decision rules

- If apply-rate headroom $a/w$ is under $1.5$ at peak write rate, then do not schedule cutover; add apply capacity or move the window.
- If outcome labels lag the canary by more than the promotion window, then gate on pre-registered drift and latency thresholds, not on unavailable quality metrics.
- If warmup exceeds $60$ seconds per replica, then shift traffic by ready capacity and pre-scale before the rollout starts.
- If new-format writes are unreadable by old code, then name the point of no return in the release plan and require explicit sign-off before crossing it.

Data validation gates should run continuously during dual-run periods, not only at cutover. Row counts, checksums over key ranges, and sampled record comparisons between old and new systems catch divergence while it is still small enough to reconcile. For model changes, the analogue is shadow scoring with disagreement analysis: sample cases where old and new models differ most, have domain experts label them, and confirm the new model is right for the right reasons before traffic shifts. Divergence discovered at cutover is a crisis; divergence discovered during dual-run is a bug report.

### Sources

- [Amazon SageMaker model deployment](https://docs.aws.amazon.com/sagemaker/latest/dg/deploy-model.html)
- [Vertex AI deploy a model to an endpoint](https://docs.cloud.google.com/vertex-ai/docs/predictions/deploy-model-api)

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

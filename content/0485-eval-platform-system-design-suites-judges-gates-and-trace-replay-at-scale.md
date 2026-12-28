---
title: 'Eval platform system design: suites, judges, gates and trace replay at scale'
group: 17 · Latest AI systems design
order: 485
---
# Eval platform system design: suites, judges, gates and trace replay at scale

> 17.4 Evaluation infrastructure · Priority high

## Definition

An eval platform is the internal system that runs quality evaluation for AI features as shared infrastructure: versioned test suites, pluggable graders (deterministic checks, model judges, human review), CI/CD gates that block regressions, and trace replay that re-runs recorded production interactions against candidate prompts or models. Teams consume it like CI for code, except the artefact under test is non-deterministic behaviour.

The design problem is trust at scale. Many teams, many suites, expensive judge calls, flaky results, and a gate that developers must believe in. A platform whose scores wobble run to run, or that can be gamed by editing the suite, will be bypassed — and a bypassed gate is worse than none, because it manufactures confidence.

## Intuition

Think of the platform as three planes. The control plane manages suites, versions, thresholds and permissions. The execution plane runs cases against candidate systems and graders, in parallel, with caching and cost controls. The evidence plane stores every run — inputs, outputs, traces, scores, grader versions — so any verdict can be audited and replayed. Separating these planes lets each scale independently: execution is compute-heavy and bursty, evidence is write-heavy and append-only, control is low-volume but consistency-critical.

Two ideas make gates trustworthy. First, identity: a suite is content-addressed by a digest of its cases, graders and thresholds, so "the suite passed" refers to an exact, immutable object. Second, paired statistics: candidate and baseline run the same cases, and the gate compares per-case outcomes, which is far more sensitive than comparing two aggregate scores.

## How it works / Formal framework

**Architecture.** Suite registry (versioned, digest-addressed) feeds a run scheduler that expands a run into case tasks on a queue. Workers execute the candidate system — prompt/model configuration, retrieval, tools in sandbox or mock — capture the full trace, then grade: deterministic checks first, judge graders second, human review for sampled or disputed cases. Results land in an append-only results store keyed by run, case and grader version. The gate service compares candidate versus baseline and returns pass/fail with a non-zero exit to CI. A replay service re-executes stored production traces against a candidate configuration, with tool calls mocked from the recording where side effects matter.

**Gate statistics.** For binary per-case outcomes, compare discordant pairs with McNemar's test: cases where baseline passed and candidate failed ($b$) versus the reverse ($c$):

$$\chi^2 = \frac{(|b-c|-1)^2}{b+c}$$

Gate on effect size plus significance, per critical slice, not on a single aggregate. Separate flakiness from regression by re-running discordant cases: a case that flips across identical runs is flaky and quarantined, not counted. Add a mutation meta-gate: periodically corrupt known-good answers and verify graders flip their verdicts — a suite that cannot detect deliberate corruption detects nothing.

**Capacity maths (hypothetical).** Suppose 40 teams, each running 20 suite executions per day averaging 500 cases: $40 \times 20 \times 500 = 400{,}000$ case executions daily. If 60% need a judge call at a hypothetical 2,000 tokens each, that is 480M judge tokens per day — the dominant cost, so judge-result caching keyed by input/output/rubric hash and deterministic-first grading are economic necessities. At 3 seconds average case latency and 400k cases over a 10-hour active window, mean concurrency is about $400{,}000 \times 3 / 36{,}000 \approx 33$ workers; provision for CI bursts at 10x mean, roughly 330 concurrent executions, with queue-based backpressure rather than synchronous waits.

**Scaling 10x / 100x.** At 10x (4M cases/day), shard execution by team with quotas, cache aggressively, tier graders (cheap judge first, escalate disagreements), and move results storage to columnar/object storage with indexed summaries. At 100x, the bottleneck becomes judge-model capacity and cost: negotiate dedicated capacity, distil small specialist graders for common rubrics, sample rather than exhaustively grade large suites, and make replay selective (failure clusters, not everything). Control plane stays small; evidence retention tiers from hot to cold storage.

## Diagram

```text
CI / developer / scheduler
        |
        v
Control plane: suite registry (digest-addressed),
thresholds, permissions
        |
        v
Run scheduler -> case task queue -> worker pool
        |              |  candidate system (sandbox)
        |              |  deterministic graders
        |              |  judge graders (cached)
        |              |  human review (sampled)
        v              v
Evidence plane: append-only runs, traces, scores
        |
        +--> Gate service: paired stats vs baseline
        |         pass / fail -> CI exit code
        +--> Trace replay: production traces vs
                  candidate config (tools mocked)
```

## Worked example

Consider a hypothetical platform rollout. All figures are illustrative. A support-AI team registers a 600-case suite; its digest pins cases, rubric and thresholds. A prompt change triggers a run: deterministic checks pass, judges grade 600 outputs with 41% served from verdict cache, and the gate compares against the baseline run on identical cases. Discordant pairs are $b=38$ regressions, $c=12$ improvements — a clear net loss concentrated in the billing slice — so the gate fails the merge and posts the failing traces to the pull request.

The team replays 2,000 recorded production traces against the candidate, confirming the billing regression on real inputs, fixes the prompt, and re-runs: $b=9$, $c=17$, gate passes. Separately, the weekly mutation meta-gate corrupts 50 accepted answers; graders flip 49 verdicts, and the one miss exposes a rubric gap that gets fixed. The platform's value is not the scores — it is that every merge decision is reproducible from stored evidence.

## Comparisons & trade-offs

| Choice | Benefit | Cost / risk |
|---|---|---|
| Content-addressed suites | Auditable, reproducible verdicts | Storage and versioning discipline |
| Paired gate statistics | Sensitive regression detection | Needs baseline runs; more compute |
| Judge-result caching | Large cost saving | Stale verdicts if key omits rubric/grader version |
| Trace replay | Real-distribution evidence pre-ship | Privacy, tool mocking, recording overhead |
| Tiered grading | Cost control at scale | Cheap-grader blind spots |
| Synchronous gate in CI | Immediate developer feedback | Latency; flaky gates block merges |

| Platform layer | AWS | GCP | Azure |
|---|---|---|---|
| Case queue | SQS | Pub/Sub / Cloud Tasks | Service Bus / Storage Queues |
| Workers | ECS / EKS / Lambda | Cloud Run / GKE | Container Apps / AKS |
| Results + traces | S3 + DynamoDB | Cloud Storage + BigQuery | Blob Storage + Cosmos DB |
| Judge models | Bedrock | Vertex AI | Azure OpenAI |
| CI integration | CodeBuild / GitHub Actions | Cloud Build | Azure DevOps Pipelines |

## Failure modes & traps

Trap one: the flaky gate. Non-determinism makes identical code pass and fail alternately; developers learn to re-run until green, and the gate becomes a slot machine. Quarantine flaky cases, re-run discordant pairs, and gate on statistics, not single runs. Trap two: suite gaming — editing cases or thresholds to make a change pass. Digest addressing plus review on suite changes makes this visible.

Further traps: cache keys that omit grader or rubric version, serving verdicts from a retired judge; replay that executes real tool side effects; production traces stored without PII controls; judge cost growing unbounded because every case gets the most expensive grader; and dashboards that report scores without linking to the underlying traces, so nobody can debug a failure. Hermetic runs matter too: pin model versions, temperature and retrieval snapshots, or "regression" may just be environment drift.

## Interview follow-ups

**1. How do you make an eval gate developers trust?**
Digest-addressed suites, paired statistics versus baseline, flaky-case quarantine, mutation meta-gates, and failing traces attached to the PR.

**2. Where does cost explode, and how do you control it?**
Judge tokens: deterministic-first grading, verdict caching with full version keys, tiered judges, sampling large suites.

**3. How does trace replay work safely?**
Record full traces, mock tool calls from recordings, scrub PII, run candidate config in sandbox, compare outcomes per trace.

**4. Candidate score equals baseline but slices differ. Gate decision?**
Fail or hold: gate per critical slice with effect-size thresholds, not on aggregate equality.

**5. What breaks first at 100x?**
Judge capacity and cost; respond with distilled graders, dedicated capacity, selective replay and sampled grading.

## Mastery check

- Draw the three planes and name each store's consistency needs.
- Compute case volume, judge tokens and worker concurrency for stated load.
- Apply McNemar's test to discordant pairs and set a gate rule.
- Design cache keys and suite digests that prevent stale verdicts.
- Specify 10x and 100x scaling moves with the first bottleneck each.

## Sources

- Kehinde Ogunlowo, LinkedIn post on eval gate design: https://www.linkedin.com/posts/kehinde-ogunlowo_llmops-aievaluation-llmevals-activity-7514634100801015808-TP1-
- Shreyansh Sharma, LinkedIn post on tiered CI eval pipelines for agents: https://www.linkedin.com/posts/sharma-shreyansh_aitesting-agenticai-llmevaluation-activity-7455116523515564032-003D
- OpenAI, Evals documentation: https://platform.openai.com/docs/guides/evals
- NVIDIA garak, LLM vulnerability scanner: https://github.com/NVIDIA/garak

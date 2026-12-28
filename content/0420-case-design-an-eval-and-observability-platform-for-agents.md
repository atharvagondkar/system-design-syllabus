---
title: Case: design an eval and observability platform for agents
group: 17 · Latest AI systems design
order: 420
---
# Case: design an eval and observability platform for agents

> 17.9 Latest AI case playbooks · Priority P0

## Prompt and objective

Design the evaluation and observability platform for a fleet of production agents: every run traced end-to-end, quality scored offline before release and online after, regressions caught before users report them, and any bad answer replayable. Scale (hypothetical): 40 agent types, 2M runs/day, average 12 steps/run, 30-day hot retention, strict PII rules on traces.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| agent traces       |     | eval +             |     | scores/alerts      |
|                    | --> | observability      | --> |                    |
|                    |     | platform           |     |                    |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- fix + regression ----+
```

## Clarifying questions to ask first

- What decisions must evals gate: model swaps, prompt changes, tool changes, retrieval index releases — all of them?
- Ground truth availability: labelled sets per agent, human review capacity, acceptable judge-model cost?
- Trace sensitivity: can prompts/tool payloads be stored raw, or must redaction happen at emission?
- Latency budget for online scoring: synchronous guardrails vs asynchronous quality scoring?
- Failure taxonomy owners: who acts on an alert at 3 a.m., and what is the rollback mechanism?

## Structure of the answer

Four layers: instrumentation (OpenTelemetry-style spans for model calls, tool calls, retrievals, guardrails), storage (hot trace store + columnar analytics + object storage for payloads), evaluation (offline golden sets, online sampled scoring, human review queues), and control (release gates, canaries, alerts, replay). Emphasise one idea throughout: a trace is the unit of debugging, an eval set is the unit of release safety, and the two must join on run ID and version stamps (prompt, model, tool schema, index version).

## Quantified model solution

Emission: an SDK wraps model/tool calls, emitting spans with `run_id, step_id, parent_id, agent_version, prompt_hash, model_id, tokens_in/out, latency_ms, tool_name, status`. Payloads go to object storage; spans carry pointers plus redacted previews. Sampling: 100% of errors and guardrail trips, 100% of runs for low-volume agents, 5–10% head-based sample for high-volume happy paths, tail-based retention for slow runs (p95+).

Hypothetical volume: 2M runs × 12 spans = 24M spans/day; at ~1.5 KB/span metadata = 36 GB/day, ~1.1 TB for 30 days hot — columnar storage with compression cuts this 5–10×. Payloads: 2M × 40 KB avg = 80 GB/day to object storage with lifecycle to cold after 30 days, delete at 13 months.

Offline evals: per-agent golden sets of 200–2,000 cases, versioned like code, run in CI on any prompt/model/tool/index change. Scorers in tiers: deterministic (schema validity, tool-call correctness, citation existence, cost/latency ceilings), model-graded rubrics (faithfulness, task completion) with judge prompts versioned and calibrated against human labels (report judge–human agreement, target Cohen's κ ≥ 0.7 before trusting a judge for gating), and human review for disagreements and new failure classes. Gate rule example: no release if task success drops >2 points or any safety scorer regresses, with paired statistical tests rather than eyeballing means — with n=500 and p≈0.8, the standard error is ~1.8 points, so small deltas are noise.

Online: asynchronous scoring on the sampled stream (faithfulness, refusal correctness, user-feedback join), drift monitors on input mix and tool-error rates, SLO dashboards per agent (success rate, p95 latency, cost/run, escalation rate). Canary: new version takes 1%→10%→50% traffic with automatic rollback if online success or guardrail-trip rate breaches thresholds for two consecutive windows.

Replay: any stored run can be re-executed against a candidate version with recorded tool responses (deterministic mode) or live tools (exploratory mode), diffing step-by-step decisions. This turns production failures into new golden cases with one click — the flywheel that keeps eval sets representative.

## Two alternates, and when each wins

**Buy (hosted LLM-observability vendor)**: wins early — tracing UI, eval runners and annotation queues in weeks; loses on data residency, per-span pricing at high volume, and custom scorers tied to internal systems. **Build on OpenTelemetry + warehouse**: wins at scale and under strict PII/residency, and joins naturally with product analytics; costs a small platform team. The pragmatic path is OTel-shaped emission from day one so the backend stays replaceable.

## Scaling and cloud mapping

Ingest through a queue/stream with backpressure — observability must never block the agent; SDK buffers and drops payloads before dropping spans. AWS: ADOT collectors, S3 payloads, Athena/Redshift analytics, Step Functions for eval runs. GCP: Cloud Trace/Monitoring, BigQuery, Cloud Run jobs. Azure: Application Insights/Azure Monitor, ADLS + Synapse/Fabric, Container Apps jobs. Keep judge models behind the same gateway as production models so cost and rate limits are visible in one place.

## Traps

Logging prompts without redaction; eval sets that only contain easy cases; a single aggregate quality score hiding per-slice regressions; judge models grading their own outputs unchecked; sampling that drops exactly the rare failures you need; version stamps missing so regressions cannot be bisected; alerts on raw volume instead of rates.

## Interview follow-ups

**Q: How do you detect a silent quality drop after a model-provider update?** A: Pin model versions where possible; run golden sets nightly against the pinned endpoint; online sampled scoring with change-point alerts per agent.

**Q: Human labelling is the bottleneck. Fix?** A: Label disagreements and low-confidence cases first (active learning), use judges for the bulk, audit judge accuracy weekly on a small human-labelled slice.

**Q: Traces contain secrets from tool outputs.** A: Redact at emission with pattern + entropy detectors, encrypt payloads with per-tenant keys, role-based trace access with audit logs, short raw-payload retention.

**Q: Offline evals pass, production fails. Why?** A: Distribution shift — mine production traces for uncovered intents, add them to golden sets, and track eval-set coverage against live input clusters.

**Q: Cost of online scoring?** A: Score a sample, use small judge models, deterministic checks first; budget scoring at 2–5% of generation spend (hypothetical target).

## Rubric and 60–90s closing

Strong answers join traces, versions and evals on one ID, tier scorers with judge calibration, show sampling/volume maths, and close the loop from production failure to golden case. Close: "Instrument every step, sample smartly, gate releases on versioned golden sets with calibrated judges, canary with auto-rollback, and make every bad run replayable — observability is what turns agents from demos into operable systems."

## Primary sources


- AWS Documentation, Choosing an AWS compute service (EC2, Lambda, ECS/EKS, Fargate, Batch): https://docs.aws.amazon.com/decision-guides/latest/decision-guides/choosing-aws-compute-service.html?tag=sekin0c-20
- Google Cloud Documentation, Select a managed container runtime environment (Cloud Run incl. functions, GKE Autopilot): https://cloud.google.com/architecture/select-managed-container-runtime-environment
- Microsoft Learn, Comparing AKS with other Azure container options (AKS Automatic, Container Apps, Functions): https://learn.microsoft.com/en-us/azure/aks/compare-container-options-with-aks
- Google Cloud Documentation, Gemini Enterprise Agent Platform name changes (Vertex AI -> Agent Platform, Agent Engine -> Agent Runtime, Vertex AI Search -> Agent Search, Vector Search 2.0 -> Agent Retrieval): https://cloud.google.com/gemini-enterprise-agent-platform/vertex-ai-name-changes
- Microsoft Learn, What is Foundry IQ? (Azure AI Search is now Foundry IQ; agentic retrieval): https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/what-is-foundry-iq

## Deep dive — derivations, edge cases and decision rules

### Statistical power and sampling economics
Eval gates fail quietly when sample sizes cannot detect the regressions they claim to block. For success rate near $p=0.8$, standard error is $\sqrt{p(1-p)/n}$. At $n=200$, that is $2.8$ percentage points; at $n=1{,}000$, $1.26$ points; at $n=5{,}000$, $0.57$ points. A gate that blocks on a $2$-point drop with $200$ cases mostly blocks noise or misses real harm. Paired comparisons on identical cases reduce variance, but only if case-level outcomes are stored and analysed as pairs.

$$
SE=\sqrt{\frac{p(1-p)}{n}},\qquad
\text{judge cost}= \text{runs}\times\text{sample rate}\times\text{cost per judged run}
$$

Online sampling has the same economics. Judging $5\%$ of $1$ million daily runs at USD 0.01 per run costs USD 500/day; judging $50\%$ costs USD $5{,}000$/day and may still miss rare safety failures unless errors and guardrail trips are sampled at $100\%$.

### A second example: travel-booking agent fleet
Hypothetical: $18$ agents handle $650{,}000$ runs/day, averaging $9$ steps. Metadata spans total $5.85$ million/day; at $1.2$ KB each, raw volume is about $7$ GB/day, or $210$ GB for $30$ days before compression. Payloads average $28$ KB per run, adding $18.2$ GB/day to object storage. Offline golden sets contain $600$ cases per agent. Sensitivity: at $p=0.85$ success, standard error for $600$ cases is $1.46$ points, so a release gate at $2$ points is only about $1.4$ standard errors and will false-block regularly; expanding critical agents to $2{,}500$ cases cuts standard error to $0.71$ points and makes the same gate meaningful. If judge cost rises from USD 0.008 to USD 0.03 per run because longer traces are judged, scoring $8\%$ online rises from USD 416 to USD $1{,}560$ daily; deterministic checks and smaller judges for routine slices reclaim budget for human review of disagreements. If sampling drops from $8\%$ to $2\%$, detection delay for a failure affecting $0.1\%$ of runs grows roughly fourfold, from hours to most of a day, unless error-triggered retention compensates.

Replay fidelity determines whether failures become assets. Recorded tool responses make replay deterministic but can hide live-tool drift; exploratory replay catches drift but cannot prove a fix caused improvement.

### Edge cases
Judge models favour verbose answers and their own phrasing. Golden sets age as products, policies, and tools change. Trace redaction can remove the exact payload needed to diagnose failure. Canary traffic may differ by region, tenant, or time of day, confounding comparisons. Alerts on aggregate success hide a collapsed slice for one language or customer tier. Human labels drift when rubric guidance changes without versioning.

### Decision rules
If a gate threshold is under two standard errors, then enlarge the eval set or widen the threshold; do not pretend precision exists. If judge-human agreement falls below Cohen's $\kappa$ of $0.7$ on a slice, then use judges for triage only on that slice. If online scoring exceeds $5\%$ of generation spend, then tier scorers and sample by risk. If a failure class appears in production but not in golden sets, then add replayed cases before the next release. If canary slices differ materially from production mix, then stratify traffic or delay promotion decisions.

Platform trust depends on label quality. Human reviewers need rubrics with examples, calibration sessions, and disagreement analysis; otherwise golden sets encode individual taste. Judge prompts and models should be versioned and revalidated whenever either changes, with agreement reported per slice rather than globally. Cost dashboards should join quality, latency, and spend per agent version so teams see whether a quality gain was bought with unsustainable judging or generation cost. Retention policy must balance replay value against PII risk, with redacted traces retained longer than raw payloads. Alerts should route to named owners with runbooks and rollback authority, or observability becomes decorative.

### Sources
- [OpenTelemetry traces concepts](https://opentelemetry.io/docs/concepts/signals/traces/)
- [Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena](https://arxiv.org/abs/2306.05685)
